"""التنقل بين السجلات المترابطة.

كل سجل يُفتح بمعرّفه الحقيقي (ID) عبر رابط صفحة + query params، فيعمل الرابط المباشر
وزر الرجوع وإعادة التحميل. لا تُستخدم الأسماء النصية كعلاقات.
"""
from __future__ import annotations

from typing import Any

import streamlit as st

PAGES: dict[str, Any] = {}          # يُملأ من streamlit_app: مفتاح → st.Page

# الكيان → (مفتاح الصفحة، اسم معامل المعرّف)
ENTITY_PAGES = {
    "patient": ("patients", "id"),
    "session": ("sessions", "id"),
    "transfer": ("transfers", "id"),
    "mentor": ("mentors", "id"),
    "plan": ("plans", "id"),
}


def register_pages(pages: dict[str, Any]) -> None:
    PAGES.update(pages)


def _target(entity: str, record_id: str) -> tuple[Any, dict[str, str]]:
    if entity in ENTITY_PAGES:
        key, param = ENTITY_PAGES[entity]
        return PAGES.get(key), {param: str(record_id)}
    return PAGES.get("record"), {"type": entity, "id": str(record_id)}


def open_record(entity: str, record_id: Any, **extra: str) -> None:
    """فتح صفحة تفاصيل سجل (يحفظ السياق السابق للرجوع)."""
    page, params = _target(entity, str(record_id))
    params.update({k: str(v) for k, v in extra.items()})
    history = st.session_state.setdefault("nav_history", [])
    current = dict(st.query_params)
    current_page = st.session_state.get("current_page_key", "")
    if current_page:
        history.append((current_page, current))
        del history[:-20]
    if page is None:
        st.query_params.update(params)
        st.rerun()
    st.switch_page(page, query_params=params)


def go_back(default_page: str = "dashboard") -> None:
    history = st.session_state.get("nav_history", [])
    if history:
        key, params = history.pop()
        st.switch_page(PAGES.get(key) or PAGES[default_page], query_params=params or None)
    st.switch_page(PAGES[default_page])


def back_button(key: str = "back", default_page: str = "dashboard") -> None:
    if st.button("→ رجوع", key=f"nav_back_{key}"):
        go_back(default_page)


def record_link(label: str, entity: str, record_id: Any, *, key: str, help: str | None = None,
                type: str = "tertiary") -> None:
    """رابط قابل للنقر يفتح تفاصيل السجل."""
    if not str(record_id or "").strip():
        st.write(label or "—")
        return
    if st.button(label or str(record_id), key=f"lnk_{key}", type=type, help=help):
        open_record(entity, record_id)


def current_id(param: str = "id") -> str:
    v = st.query_params.get(param, "")
    return str(v) if v else ""


def set_current_page(key: str) -> None:
    st.session_state["current_page_key"] = key
