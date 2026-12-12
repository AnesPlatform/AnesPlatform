from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from core.utils import truthy
from services.mentor_service import MentorService
from ui.components import field_links, hero, name_lookups, selectable_table, show_table
from ui.navigation import back_button, current_id, set_current_page


def render() -> None:
    set_current_page("mentors")
    repo = get_repo(); user = current_user(); lk = name_lookups(repo)
    mid = current_id()
    rows = MentorService(repo).mentors()
    if not user.is_admin:
        rows = [r for r in rows if str(r.get("Mentor_ID")) == user.mentor_id] if not mid else rows
    if not mid:
        st.title("مقدمو الخدمات")
        selectable_table(rows, "mentor", "Mentor_ID", ["Full_Name", "Gender", "City", "Specialty", "Role_Type",
                                                        "Delivery_Mode", "Provider_Agreement_Status"], lk,
                         key="mentors_list", empty_text="لا توجد سجلات")
        return
    back_button("mentor", "mentors")
    m = repo.get("Mentors", mid)
    if not m:
        st.error("مقدم الخدمة غير موجود"); return
    hero(str(m.get("Full_Name") or mid), str(m.get("Specialty") or ""), [("الحساب", m.get("Account_Status")),
                                                                        ("الاتفاقية", m.get("Provider_Agreement_Status"))])
    fields = ["Full_Name", "Gender", "Mobile", "Official_Email", "City", "Region", "Specialty", "Role_Type",
              "Authorized_Services", "Delivery_Mode", "Provider_Agreement_Status"]
    if user.is_admin or user.mentor_id == mid:
        field_links({k: m.get(k, "") for k in fields}, lk, key=f"m_{mid}")
    st.subheader("التوافر")
    show_table([r for r in repo.rows("توافر المرشدين") if str(r.get("Mentor_ID")) == mid],
               ["Delivery_Mode", "Facility_ID", "Available_Days", "Available_Times", "Effective_From", "Effective_To"], lk,
               empty_text="لا يوجد توافر مسجل")
    if user.is_admin or user.mentor_id == mid:
        st.subheader("المرضى المسندون (إسناد أساسي نشط)")
        pids = {str(a.get("Patient_ID")) for a in repo.rows("إسناد المرشد")
                if str(a.get("Mentor_ID")) == mid and str(a.get("Status")) == "نشط" and truthy(a.get("Is_Primary"))}
        selectable_table([p for p in repo.rows("Patients") if str(p.get("Patient_ID")) in pids], "patient", "Patient_ID",
                         ["الاسم", "File_Status", "Life_Status"], lk, key=f"m_pat_{mid}", empty_text="لا يوجد مرضى")
