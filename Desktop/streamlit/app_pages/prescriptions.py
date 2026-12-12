from __future__ import annotations

import streamlit as st

from core.context import get_repo
from config.settings import PRESCRIPTION_LINK_FALLBACK
from ui.components import name_lookups, selectable_table, show_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("prescriptions")
    repo=get_repo(); st.title("وصفات العلاج الشرعي")
    rows=repo.rows("وصفات العلاج الشرعي")
    display=[]
    for r in rows:
        x=dict(r); link=str(x.get("File_Link",""))
        if not link.startswith("http"): x["File_Link"]=PRESCRIPTION_LINK_FALLBACK.get(str(x.get("Prescription_ID")),link)
        display.append(x)
    show_table(display,column_config={"File_Link":st.column_config.LinkColumn("الملف",display_text="فتح الوصفة")})
    st.subheader("التوصيات المسجلة")
    lk=name_lookups(repo)
    lk["Prescription_ID"]={str(r.get("Prescription_ID")):str(r.get("Prescription_Title") or r.get("Prescription_ID")) for r in rows}
    from core.context import current_user
    from services.patient_service import PatientService
    user=current_user(); allowed={str(p.get("Patient_ID")) for p in PatientService(repo).visible_patients(user)}
    recs=[r for r in repo.rows("توصيات الوصفات") if user.is_admin or str(r.get("Patient_ID")) in allowed]
    selectable_table(list(reversed(recs[-100:])),"recommendation","Recommendation_ID",["Patient_ID","Prescription_ID","Mentor_ID","Recommended_At","Send_Status"],lk,key="rx_recs",empty_text="لا توجد توصيات مسجلة")
