from __future__ import annotations

import streamlit as st
from core.context import get_repo


def render() -> None:
    repo=get_repo(); st.title("المتجر")
    rows=repo.rows("المتجر")
    if not rows:
        st.info("رابط المتجر غير مسجل")
        return
    link=str(rows[0].get("رابط المتجر", ""))
    if link.startswith("http"):
        st.link_button("فتح المتجر",link,type="primary")
    else:
        st.write(link or "لا يوجد رابط")
