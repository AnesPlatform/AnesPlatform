from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.patient_rules import PatientRules
from services.patient_service import PatientService
from ui.components import name_lookups, selectable_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("plan_assignments")
    repo = get_repo(); user = current_user(); rules = PatientRules(repo)
    st.title("الخطط الحالية")
    visible = {str(p.get("Patient_ID")) for p in PatientService(repo).visible_patients(user)}
    only_active = st.toggle("الخطط غير المغلقة فقط", value=True)
    rows = []
    for a in repo.rows("إسناد الخطط"):
        if str(a.get("Patient_ID")) not in visible:
            continue
        if only_active and rules.assignment_closed(a):
            continue
        done, total = rules.assignment_progress(a)
        rows.append({**a, "التقدم": f"{done} من {total}"})
    selectable_table(list(reversed(rows)), "plan_assignment", "Assignment_ID",
                     ["Patient_ID", "Plan_ID", "Status", "التقدم", "Start_Date", "End_Date", "Mentor_ID", "Followup_Status"],
                     name_lookups(repo), key="pa_list", empty_text="لا توجد خطط")
