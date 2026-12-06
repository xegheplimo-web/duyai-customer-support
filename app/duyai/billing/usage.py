"""Gói sử dụng, đo mức tiêu thụ và chặn chi phí tăng bất thường."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from .. import tenants
from ..db import row, rows, scalar, system_conn, tenant_conn


@dataclass
class BudgetDecision:
    ok: bool
    reason: str = ""
    pause_auto: bool = False


def period_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def list_plans() -> list[dict[str, Any]]:
    with system_conn() as c:
        return rows(c, "SELECT * FROM plans ORDER BY sort_order")


def plan_of(tenant: dict[str, Any]) -> dict[str, Any]:
    with system_conn() as c:
        p = row(c, "SELECT * FROM plans WHERE code = :c", c=tenant.get("plan_code") or "free")
    return p or {"code": "free", "name": "Dùng thử", "limits": {}}


def usage(tenant_id: int) -> dict[str, Any]:
    with tenant_conn(tenant_id) as c:
        u = row(c, "SELECT * FROM usage_counters WHERE tenant_id = :t AND period = :p", t=tenant_id, p=period_now()) or {}
        kb_bytes = scalar(c, "SELECT coalesce(sum(file_size),0) FROM documents WHERE tenant_id = :t AND status <> 'superseded'", t=tenant_id)
        hour_cost = scalar(c, "SELECT coalesce(sum(cost_usd),0) FROM usage_hourly WHERE tenant_id = :t AND hour >= date_trunc('hour', now())", t=tenant_id)
        day_avg = scalar(c, """SELECT coalesce(avg(cost_usd),0) FROM usage_hourly WHERE tenant_id = :t
                               AND hour >= now() - interval '24 hours' AND hour < date_trunc('hour', now())""", t=tenant_id)
    t = tenants.get(tenant_id) or {}
    return {
        "ai_messages": int(u.get("ai_messages") or 0),
        "tokens": int((u.get("tokens_in") or 0) + (u.get("tokens_out") or 0) + (u.get("embed_tokens") or 0)),
        "image_ops": int(u.get("image_ops") or 0),
        "cost_usd": float(u.get("cost_usd") or 0),
        "kb_mb": round(float(kb_bytes or 0) / 1024 / 1024, 2),
        "channels": len(t.get("inbox_ids") or []),
        "hour_cost_usd": float(hour_cost or 0),
        "day_avg_hour_cost_usd": float(day_avg or 0),
    }


LIMIT_LABELS = {
    "ai_messages": "Tin nhắn AI / tháng",
    "tokens": "Token / tháng",
    "image_ops": "Lượt xử lý hình ảnh / tháng",
    "kb_mb": "Dung lượng kho kiến thức (MB)",
    "channels": "Số kênh kết nối",
    "monthly_cost_usd": "Chi phí AI tối đa / tháng (USD)",
}


def summary(tenant: dict[str, Any]) -> dict[str, Any]:
    plan = plan_of(tenant)
    limits = plan.get("limits") or {}
    u = usage(tenant["id"])
    used_map = {"ai_messages": u["ai_messages"], "tokens": u["tokens"], "image_ops": u["image_ops"],
                "kb_mb": u["kb_mb"], "channels": u["channels"], "monthly_cost_usd": round(u["cost_usd"], 4)}
    items = []
    for key, label in LIMIT_LABELS.items():
        lim = limits.get(key)
        used = used_map.get(key, 0)
        pct = round(100 * used / lim, 1) if lim else 0
        capacity = key in ("channels", "kb_mb")   # sức chứa: dùng đủ chưa phải là vượt
        if capacity:
            level = "danger" if pct > 100 else ("warn" if pct >= 90 else "ok")
            msg = "Đã dùng tối đa" if pct >= 100 else "Sắp đầy"
        else:
            level = "danger" if pct >= 100 else ("warn" if pct >= 80 else "ok")
            msg = "Đã hết hạn mức" if pct >= 100 else "Sắp hết hạn mức"
        items.append({"key": key, "label": label, "used": used, "limit": lim, "pct": pct, "level": level, "message": msg})
    return {"plan": plan, "items": items, "usage": u,
            "warnings": [i for i in items if i["level"] != "ok"],
            "auto_paused_reason": tenant.get("auto_paused_reason")}


def check(tenant: dict[str, Any], kind: str, *, extra_bytes: int = 0) -> BudgetDecision:
    """Kiểm tra trước khi tiêu tốn tài nguyên. kind: ai_message | image | kb_upload | llm."""
    limits = (plan_of(tenant).get("limits") or {})
    u = usage(tenant["id"])
    if limits.get("monthly_cost_usd") is not None and u["cost_usd"] >= float(limits["monthly_cost_usd"]):
        return BudgetDecision(False, "Đã hết hạn mức chi phí AI của tháng")
    if kind in ("ai_message", "llm") and limits.get("tokens") and u["tokens"] >= int(limits["tokens"]):
        return BudgetDecision(False, "Đã dùng hết số token của gói")
    if kind == "ai_message" and limits.get("ai_messages") and u["ai_messages"] >= int(limits["ai_messages"]):
        return BudgetDecision(False, "Đã dùng hết số tin nhắn AI của gói")
    if kind == "image" and limits.get("image_ops") and u["image_ops"] >= int(limits["image_ops"]):
        return BudgetDecision(False, "Đã dùng hết lượt xử lý hình ảnh của gói")
    if kind == "kb_upload" and limits.get("kb_mb") and u["kb_mb"] + extra_bytes / 1024 / 1024 > float(limits["kb_mb"]):
        return BudgetDecision(False, f"Vượt dung lượng kho kiến thức của gói ({limits['kb_mb']} MB)")
    # Chống chi phí tăng bất thường: vượt trần theo giờ, hoặc gấp 5 lần trung bình 24 giờ qua
    hourly_cap = limits.get("hourly_cost_usd")
    if hourly_cap and u["hour_cost_usd"] >= float(hourly_cap):
        return BudgetDecision(False, "Chi phí trong giờ vượt trần cho phép – tạm dừng chế độ Tự động", pause_auto=True)
    if u["day_avg_hour_cost_usd"] > 0 and u["hour_cost_usd"] > 0.2 and u["hour_cost_usd"] > 5 * u["day_avg_hour_cost_usd"]:
        return BudgetDecision(False, "Chi phí tăng bất thường (gấp 5 lần bình thường) – tạm dừng chế độ Tự động", pause_auto=True)
    return BudgetDecision(True)


def record(tenant_id: int, *, tokens_in: int = 0, tokens_out: int = 0, cost_usd: float = 0.0, ai_message: bool = False,
           image: bool = False, embed_tokens: int = 0) -> None:
    with tenant_conn(tenant_id) as c:
        c.execute(text("""INSERT INTO usage_counters(tenant_id, period, ai_messages, tokens_in, tokens_out, embed_tokens, image_ops, cost_usd)
                          VALUES (:t, :p, :m, :ti, :to, :et, :im, :c)
                          ON CONFLICT (tenant_id, period) DO UPDATE SET
                            ai_messages = usage_counters.ai_messages + EXCLUDED.ai_messages,
                            tokens_in = usage_counters.tokens_in + EXCLUDED.tokens_in,
                            tokens_out = usage_counters.tokens_out + EXCLUDED.tokens_out,
                            embed_tokens = usage_counters.embed_tokens + EXCLUDED.embed_tokens,
                            image_ops = usage_counters.image_ops + EXCLUDED.image_ops,
                            cost_usd = usage_counters.cost_usd + EXCLUDED.cost_usd"""),
                  {"t": tenant_id, "p": period_now(), "m": 1 if ai_message else 0, "ti": tokens_in, "to": tokens_out,
                   "et": embed_tokens, "im": 1 if image else 0, "c": cost_usd})
        if cost_usd or tokens_in or tokens_out:
            c.execute(text("""INSERT INTO usage_hourly(tenant_id, hour, calls, cost_usd) VALUES (:t, date_trunc('hour', now()), 1, :c)
                              ON CONFLICT (tenant_id, hour) DO UPDATE SET calls = usage_hourly.calls + 1, cost_usd = usage_hourly.cost_usd + EXCLUDED.cost_usd"""),
                      {"t": tenant_id, "c": cost_usd})


def pause_auto(tenant_id: int, reason: str) -> None:
    t = tenants.get(tenant_id)
    if t and not t.get("auto_paused_reason"):
        tenants.update(tenant_id, auto_paused_reason=reason, auto_paused_at=datetime.now(timezone.utc))
        tenants.audit(tenant_id, "system", "billing.pause_auto", {"reason": reason})


def resume_auto(tenant_id: int, actor: str) -> None:
    tenants.update(tenant_id, auto_paused_reason=None, auto_paused_at=None)
    tenants.audit(tenant_id, actor, "billing.resume_auto", {})
