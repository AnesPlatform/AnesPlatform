from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from services.patient_service import PatientService
from ui.components import name_lookups, selectable_table
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("assessments")
    repo = get_repo(); user = current_user(); lk = name_lookups(repo)
    st.title("المقاييس والتقييمات")
    st.info("المؤشرات القبلية تُجرى داخل الجلسة الأولى، وبقية المقاييس من ملف المريض بعد اكتمالها.")
    allowed = {str(p.get("Patient_ID")) for p in PatientService(repo).visible_patients(user)}
    vis = lambda r: user.is_admin or str(r.get("Patient_ID")) in allowed  # noqa: E731
    kind = st.radio("النوع", ["قياسات المؤشرات", "المقاييس التخصصية", "التقييمات المهنية"], horizontal=True)
    if kind == "قياسات المؤشرات":
        results = {str(r.get("Assessment_ID")): r for r in repo.rows("نتائج المؤشرات")}
        rows = [{**a, **{k: v for k, v in results.get(str(a.get("Assessment_ID")), {}).items() if k != "Assessment_ID"}}
                for a in repo.rows("سجل الإجابات") if vis(a)]
        selectable_table(list(reversed(rows)), "assessment", "Assessment_ID",
                         ["Patient_ID", "Stage", "Created_At", "Plan_ID", "Rule_ID"], lk, key="as_ind", empty_text="لا توجد قياسات")
    elif kind == "المقاييس التخصصية":
        selectable_table(list(reversed([r for r in repo.rows("طلبات المقاييس التخصصية") if vis(r)])), "scale_request",
                         "Special_Request_ID", ["Patient_ID", "Special_Scale_Code", "Status", "Requested_At"], lk,
                         key="as_spa", empty_text="لا توجد طلبات")
    else:
        selectable_table(list(reversed([r for r in repo.rows("تطبيقات التقييم المهني") if vis(r)])), "professional",
                         "Assessment_ID", ["Patient_ID", "Tool_ID", "Assessment_Status", "Assessment_Date"], lk,
                         key="as_prof", empty_text="لا توجد تقييمات")
