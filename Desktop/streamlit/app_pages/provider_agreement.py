from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.mentor_service import MentorService


def render() -> None:
    st.title("اتفاقية مقدم الخدمة")
    repo = get_repo(); user = current_user(); service = MentorService(repo)
    rows = repo.rows("فتح اتفاقية مقدم الخدمة")
    link = str(rows[0].get("اتفاقية مقدم الخدمة", "")) if rows else ""
    version = str(rows[0].get("النسخة", "V1")) if rows else "V1"
    st.info(
        "أقرّ بالاطلاع على ضوابط تقديم الخدمة وسياسة الخصوصية وحماية بيانات المستفيدين، "
        "والالتزام بسرية المعلومات وعدم استخدامها أو مشاركتها خارج نطاق تقديم الخدمة، "
        "والالتزام بالأنظمة واللوائح والتعليمات المعتمدة في منصة أنيس وجمعية لطيف الصحية."
    )
    st.caption(f"نسخة الاتفاقية: {version}")
    if link:
        st.link_button("استعراض الاتفاقية كاملة", link)
    c1, c2 = st.columns(2)
    with c1:
        if st.button("موافق", type="primary", use_container_width=True):
            service.accept_provider_agreement(user.mentor_id)
            st.success("تم تسجيل الموافقة")
            st.rerun()
    with c2:
        if st.button("غير موافق", use_container_width=True):
            repo.update("Mentors", user.mentor_id, {"Provider_Agreement_Status": "غير موافق"})
            st.warning("لا يمكن الدخول إلى خدمات المنصة دون الموافقة على الاتفاقية.")
