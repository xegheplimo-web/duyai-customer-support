"""Giờ hoạt động của AI."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .config_schema import DAY_KEYS


def within(hours: dict[str, Any] | None, now: datetime | None = None) -> bool:
    if not hours or not hours.get("enabled"):
        return True
    try:
        tz = ZoneInfo(hours.get("tz") or "Asia/Ho_Chi_Minh")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("Asia/Ho_Chi_Minh")
    now = (now or datetime.now(tz)).astimezone(tz)
    ranges = (hours.get("days") or {}).get(DAY_KEYS[now.weekday()]) or []
    hm = now.strftime("%H:%M")
    for r in ranges:
        if len(r) == 2 and r[0] <= hm < r[1]:
            return True
        if len(r) == 2 and r[1] < r[0] and (hm >= r[0] or hm < r[1]):  # qua nửa đêm, vd 20:00-02:00
            return True
    return False
