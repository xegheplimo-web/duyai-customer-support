"""Cấu hình AI của tài khoản, mẫu cài đặt sẵn, quan hệ liên hệ và cách gộp cấu hình chung + riêng."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Mode = Literal["off", "suggest", "approve", "auto"]
MODE_LABELS = {"off": "Tắt AI", "suggest": "Gợi ý", "approve": "Chờ duyệt", "auto": "Tự động"}
MemoryMode = Literal["off", "short", "long"]
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_LABELS = {"mon": "Thứ 2", "tue": "Thứ 3", "wed": "Thứ 4", "thu": "Thứ 5", "fri": "Thứ 6", "sat": "Thứ 7", "sun": "Chủ nhật"}


class Hours(BaseModel):
    enabled: bool = False                       # False = hoạt động 24/7
    tz: str = "Asia/Ho_Chi_Minh"
    days: dict[str, list[list[str]]] = Field(default_factory=lambda: {d: [["08:00", "22:00"]] for d in DAY_KEYS})


class Handoff(BaseModel):
    on_request: bool = True            # khách muốn gặp người thật
    on_complaint: bool = True          # khách phàn nàn, bức xúc
    on_missing_info: bool = True       # AI thiếu dữ liệu để trả lời
    on_unconfirmed: bool = True        # giá/thông số chưa xác nhận hoặc mâu thuẫn
    keywords: str = "gặp nhân viên, người thật, quản lý, tổng đài, khiếu nại"
    resume_after_minutes: int = 0      # 0 = chỉ bật lại thủ công sau khi người thật tiếp quản
    message: str = "Dạ em đã chuyển cho nhân viên phụ trách, anh/chị vui lòng chờ trong giây lát ạ."


class AIConfig(BaseModel):
    assistant_name: str = "Trợ lý DuyAI"
    role: str = "Nhân viên chăm sóc khách hàng"
    self_pronoun: str = "em"
    address_as: str = "anh/chị"
    style: str = "Lịch sự, thân thiện, rõ ràng"
    language: Literal["vi", "en", "auto"] = "auto"
    goal: str = "Giải đáp đúng thắc mắc của khách dựa trên dữ liệu của cửa hàng"
    business_info: str = ""
    allowed_topics: str = "Sản phẩm, giá bán, cách sử dụng, chính sách đã có trong kho kiến thức"
    forbidden_topics: str = "Chính trị, tôn giáo, thông tin cá nhân của người khác, so sánh tiêu cực với đối thủ"
    reply_length: Literal["short", "medium", "long"] = "short"
    hours: Hours = Field(default_factory=Hours)
    handoff: Handoff = Field(default_factory=Handoff)
    memory_mode: MemoryMode = "long"
    default_mode: Mode = "approve"
    max_auto_replies_per_hour: int = 20
    template: str = "support"


RELATIONSHIPS: dict[str, dict[str, Any]] = {
    "default":      {"label": "Mặc định (theo cài đặt chung)", "style": None, "ai_enabled": True},
    "new_customer": {"label": "Khách hàng mới", "style": "Tư vấn chi tiết, kiên nhẫn, hỏi rõ nhu cầu", "ai_enabled": True},
    "customer":     {"label": "Khách hàng quen", "style": "Thân thiện, nhớ nhu cầu trước đó", "ai_enabled": True},
    "vip":          {"label": "Khách VIP", "style": "Chu đáo, ưu tiên, nhắc đến chính sách VIP nếu có trong kiến thức", "ai_enabled": True},
    "partner":      {"label": "Đối tác", "style": "Chuyên nghiệp, ngắn gọn, chính xác", "ai_enabled": True},
    "friend":       {"label": "Bạn bè", "style": "Thân mật, tự nhiên", "ai_enabled": True},
    "family":       {"label": "Người thân", "style": "Gần gũi", "ai_enabled": False},  # không tự trả lời nếu chưa bật riêng
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "sales": {"label": "Nhân viên bán hàng", "role": "Nhân viên tư vấn bán hàng", "style": "Nhiệt tình, chủ động gợi ý sản phẩm phù hợp",
              "goal": "Hiểu nhu cầu, tư vấn đúng sản phẩm và hướng khách tới đặt hàng", "reply_length": "short", "default_mode": "approve"},
    "support": {"label": "Chăm sóc khách hàng", "role": "Nhân viên chăm sóc khách hàng", "style": "Lịch sự, kiên nhẫn, rõ ràng",
                "goal": "Giải đáp thắc mắc và hỗ trợ sau bán hàng", "reply_length": "medium", "default_mode": "approve"},
    "personal": {"label": "Trợ lý cá nhân", "role": "Trợ lý cá nhân", "self_pronoun": "mình", "address_as": "bạn",
                 "style": "Tự nhiên, gần gũi", "goal": "Trả lời giúp chủ tài khoản những câu hỏi thường gặp, hẹn lịch khi cần",
                 "reply_length": "short", "default_mode": "suggest"},
    "partner": {"label": "Hỗ trợ đối tác", "role": "Đầu mối hỗ trợ đối tác", "self_pronoun": "tôi", "address_as": "anh/chị",
                "style": "Chuyên nghiệp, ngắn gọn", "goal": "Cung cấp thông tin hợp tác, chính sách đại lý đã có trong kiến thức",
                "reply_length": "medium", "default_mode": "approve"},
    "custom": {"label": "Tùy chỉnh theo nhu cầu"},
}


def default_config(template: str = "support") -> dict[str, Any]:
    cfg = AIConfig().model_dump()
    return apply_template(cfg, template)


def apply_template(cfg: dict[str, Any], template: str) -> dict[str, Any]:
    t = TEMPLATES.get(template, {})
    out = dict(cfg)
    for k, v in t.items():
        if k != "label":
            out[k] = v
    out["template"] = template
    return AIConfig.model_validate(out).model_dump()


def validate_config(data: dict[str, Any]) -> dict[str, Any]:
    return AIConfig.model_validate(data).model_dump()


class ContactSettingsIn(BaseModel):
    contact_name: str = ""
    relationship: str = "default"
    display_name: str | None = None
    address_as: str | None = None
    style: str | None = None
    instructions: str | None = None
    notes: str | None = None
    knowledge_scope: dict[str, Any] = Field(default_factory=lambda: {"mode": "all", "document_ids": []})
    confidential: str | None = None
    hours: dict[str, Any] | None = None
    ai_enabled: bool | None = None
    mode: Mode | None = None
    memory_mode: MemoryMode | None = None


def effective_for_contact(account_cfg: dict[str, Any], contact: dict[str, Any] | None) -> dict[str, Any]:
    """Gộp: cấu hình chung → mặc định của loại quan hệ → cấu hình riêng của liên hệ.

    Cấu hình riêng chỉ thay đổi cách giao tiếp/phạm vi; không thể nới lỏng các quy tắc an toàn
    (chống bịa, chủ đề cấm, giới hạn chi phí) vì những quy tắc đó nằm ngoài phần được gộp.
    """
    eff = dict(account_cfg)
    eff["contact"] = {}
    if not contact:
        eff["ai_enabled"] = True
        eff["mode"] = account_cfg.get("default_mode", "approve")
        return eff
    rel = RELATIONSHIPS.get(contact.get("relationship") or "default", RELATIONSHIPS["default"])
    if rel.get("style"):
        eff["style"] = rel["style"]
    ai_enabled = rel.get("ai_enabled", True)
    if contact.get("ai_enabled") is not None:
        ai_enabled = bool(contact["ai_enabled"])
    eff["ai_enabled"] = ai_enabled
    for k in ("style", "address_as"):
        if contact.get(k):
            eff[k] = contact[k]
    if contact.get("memory_mode"):
        eff["memory_mode"] = contact["memory_mode"]
    if contact.get("hours"):
        eff["hours"] = {**account_cfg.get("hours", {}), **contact["hours"]}
    eff["mode"] = contact.get("mode") or account_cfg.get("default_mode", "approve")
    eff["contact"] = {
        "relationship": contact.get("relationship") or "default",
        "relationship_label": rel["label"],
        "display_name": contact.get("display_name") or contact.get("contact_name") or "",
        "instructions": contact.get("instructions") or "",
        "notes": contact.get("notes") or "",
        "confidential": contact.get("confidential") or "",
        "knowledge_scope": contact.get("knowledge_scope") or {"mode": "all", "document_ids": []},
    }
    return eff
