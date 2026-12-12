from __future__ import annotations

import streamlit as st

from core.context import current_email, get_repo
from core.errors import AnesError
from services.mentor_service import MentorService


def render() -> None:
    st.title("تسجيل مقدم الخدمة")
    st.caption("يُستكمل هذا النموذج أول مرة فقط، ثم تظهر اتفاقية مقدم الخدمة.")
    repo = get_repo(); service = MentorService(repo); email = current_email()
    with st.form("provider_registration"):
        full_name = st.text_input("الاسم الكامل *")
        gender = st.selectbox("الجنس *", ["ذكر", "أنثى"])
        mobile = st.text_input("رقم الجوال *")
        city = st.text_input("المدينة")
        region = st.text_input("المنطقة")
        qualification = st.text_input("المؤهل")
        specialty = st.text_input("التخصص")
        role_type = st.selectbox("نوع مقدم الخدمة", ["مرشد", "طبيب", "مستشار"])
        delivery_modes = st.multiselect("طريقة تقديم الخدمة", ["حضوري", "عن بعد"])
        submitted = st.form_submit_button("حفظ واستمرار", type="primary")
    if submitted:
        if not full_name or not mobile:
            st.error("الاسم والجوال مطلوبان")
            return
        try:
            service.register_provider(email, {
                "Full_Name": full_name,
                "Gender": gender,
                "Mobile": mobile,
                "City": city,
                "Region": region,
                "Qualification": qualification,
                "Specialty": specialty,
                "Role_Type": role_type,
                "Delivery_Mode": " , ".join(delivery_modes),
                "Account_Status": "نشط",
            })
            st.success("تم حفظ بيانات مقدم الخدمة. انتقل إلى اتفاقية مقدم الخدمة.")
            st.rerun()
        except AnesError as exc:
            st.error(str(exc))
