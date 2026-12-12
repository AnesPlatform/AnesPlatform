from __future__ import annotations

from datetime import date, datetime, timedelta

import streamlit as st

from core.context import current_user, get_repo
from core.errors import AnesError
from services.scheduling_service import SchedulingService
from ui.navigation import set_current_page
from ui.components import name_lookups, show_table

DAY_OPTIONS=["السبت","الأحد","الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة"]
TIME_OPTIONS=[f"{h:02d}:{m:02d}:00" for h in range(8,22) for m in (0,30)]


def render() -> None:
    set_current_page("availability")
    repo=get_repo(); user=current_user(); service=SchedulingService(repo)
    st.title("توافر المرشدين")
    mentors=repo.rows("Mentors")
    if user.is_admin:
        ids=[str(m.get("Mentor_ID")) for m in mentors]; labels={str(m.get("Mentor_ID")):str(m.get("Full_Name")) for m in mentors}
        mentor_id=st.selectbox("المرشد",ids,format_func=lambda x:labels.get(x,x)) if ids else ""
    else:
        mentor_id=user.mentor_id
        st.caption(f"المرشد: {user.mentor_name}")
    existing=[r for r in repo.rows("توافر المرشدين") if str(r.get("Mentor_ID"))==mentor_id]
    show_table(existing,["Delivery_Mode","Facility_ID","Available_Days","Available_Times","Effective_From","Effective_To","Max_Daily_Sessions","Availability_Status"],name_lookups(repo))
    with st.form("availability_form"):
        mode=st.radio("طريقة التقديم",["حضوري","عن بعد"],horizontal=True)
        facilities=repo.rows("الجهات الصحية")
        fac_ids=[str(f.get("Facility_ID")) for f in facilities]; fac_labels={str(f.get("Facility_ID")):str(f.get("اسم العرض") or f.get("اسم الجهة الصحية / المنشأة")) for f in facilities}
        facility=st.selectbox("المنشأة للحضوري",[""]+fac_ids,format_func=lambda x:"—" if not x else fac_labels.get(x,x))
        days=st.multiselect("أيام التوفر",DAY_OPTIONS)
        times=st.multiselect("الأوقات المتاحة",TIME_OPTIONS)
        start=st.date_input("سريان التوافر من",value=date.today())
        max_daily=st.number_input("الحد الأقصى للجلسات يوميًا (اختياري)",min_value=0,max_value=30,value=0)
        ok=st.form_submit_button("حفظ التوافر وتوليد المواعيد",type="primary")
    if ok:
        try:
            aid=service.add_availability(mentor_id,mode,facility,days,times,start,int(max_daily) if max_daily else None)
            st.success("تم حفظ التوافر وتوليد المواعيد بنجاح")
            st.rerun()
        except AnesError as exc: st.error(str(exc))
