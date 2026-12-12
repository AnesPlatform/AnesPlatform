from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.journey_service import JourneyService, STAGE_NEW
from services.mentor_service import MentorService
from services.patient_rules import PatientRules
from services.patient_service import PatientService
from services.session_service import SessionService
from ui.components import name_lookups, selectable_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("dashboard")
    repo = get_repo(); user = current_user()
    st.title("لوحة التحكم")
    rules = PatientRules(repo); journey = JourneyService(repo); lk = name_lookups(repo)
    patients = PatientService(repo).visible_patients(user)
    sessions_service = SessionService(repo)
    sessions = sessions_service.visible_sessions(user)
    active_sessions = [s for s in sessions if str(s.get("Session_Status")) not in {"مكتملة", "ملغاة"}]
    my_tasks = [s for s in active_sessions if [a for a in sessions_service.actions_for(s, user) if a not in {"cancel", "delegate"}]]
    transfers = MentorService(repo).transfer_requests(user)
    pids = {str(p.get("Patient_ID")) for p in patients}
    active_plans = [a for a in repo.rows("إسناد الخطط") if str(a.get("Patient_ID")) in pids and not rules.assignment_closed(a)]
    new_patients = [p for p in patients if rules.patient_is_active(p) and journey.stage(str(p.get("Patient_ID"))) == STAGE_NEW]

    c = st.columns(5)
    c[0].metric("المرضى", len(patients))
    c[1].metric("بانتظار الجلسة الأولى", len(new_patients))
    c[2].metric("الجلسات النشطة", len(active_sessions))
    c[3].metric("الخطط الجارية", len(active_plans))
    c[4].metric("طلبات النقل", len(transfers))

    st.subheader("مهامي الآن")
    selectable_table(my_tasks, "session", "Support_Session_Record_ID",
                     ["Patient_ID", "Plan_Session_ID", "Session_Date", "Scheduled_Start_At", "Session_Status"], lk,
                     key="dash_tasks", empty_text="لا توجد جلسات تنتظر إجراءً منك")
    if new_patients:
        st.subheader("مرضى جدد بانتظار الجلسة الأولى")
        selectable_table(new_patients, "patient", "Patient_ID", ["الاسم", "Primary_Mentor_ID", "Registered_At"], lk,
                         key="dash_new")
    if transfers:
        st.subheader("طلبات نقل بانتظار القرار")
        selectable_table(transfers, "transfer", "Mentor_Assignment_ID", ["Patient_ID", "Mentor_ID", "Assigned_At"], lk,
                         key="dash_tr")
