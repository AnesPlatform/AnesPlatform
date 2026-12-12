from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.session_service import SessionService
from ui.components import name_lookups, selectable_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("delegated")
    repo = get_repo(); user = current_user()
    st.title("الجلسات المحالة")
    active = st.toggle("الإحالات النشطة فقط", value=True)
    rows = SessionService(repo).delegated_sessions(user, active_only=active)
    selectable_table(list(reversed(rows)), "session", "Support_Session_Record_ID",
                     ["Patient_ID", "Plan_Session_ID", "Session_Status", "Original_Mentor_ID", "Delegated_To_Mentor_ID",
                      "Session_Date", "Delegation_Reason"], name_lookups(repo), key="deleg_list",
                     empty_text="لا توجد جلسات محالة")
    st.caption("المرشد المحال إليه يحدد الموعد ويبدأ الجلسة؛ المرشد الأصلي يبقى صاحب الجلسة وتعود له الجلسة التالية.")
