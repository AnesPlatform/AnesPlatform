from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.patient_service import PatientService
from ui.components import name_lookups, selectable_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("visits")
    repo = get_repo(); user = current_user(); st.title("الزيارات")
    allowed = {str(p.get("Patient_ID")) for p in PatientService(repo).visible_patients(user)}
    rows = [r for r in repo.rows("الزيارات") if user.is_admin or str(r.get("Patient_ID")) in allowed]
    selectable_table(list(reversed(rows)), "visit", "Visit_ID",
                     ["Patient_ID", "Mentor_ID", "Visit_Start_At", "Visit_Status", "Visit_Summary"], name_lookups(repo),
                     key="visits_list", empty_text="لا توجد زيارات مسجلة")
    st.caption("تسجيل زيارة جديدة يتم من ملف المريض › الزيارات.")
