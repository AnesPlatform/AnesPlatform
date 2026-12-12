from __future__ import annotations

import streamlit as st

from core.context import get_repo
from ui.components import name_lookups, selectable_table, show_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("services")
    repo=get_repo(); st.title("الخدمات")
    lk=name_lookups(repo)
    show_table(repo.rows("Services"),empty_text="لا توجد خدمات مسجلة")
    st.subheader("إحالات الخدمات التخصصية")
    selectable_table(repo.rows("إحالات الخدمات التخصصية"),"referral","Referral_ID",["Patient_ID","Service_ID","Referring_Mentor_ID","Referral_Status","Created_At"],lk,key="ref_list",empty_text="لا توجد إحالات")
