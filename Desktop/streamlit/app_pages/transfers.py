from __future__ import annotations

import streamlit as st

from config.settings import PENDING_ASSIGNMENT
from core.context import current_user, get_repo
from core.errors import AnesError
from services.mentor_service import MentorService
from services.permission_service import can_decide_transfer, can_view_patient
from ui.components import field_links, hero, name_lookups, selectable_table
from ui.navigation import back_button, current_id, set_current_page


def render() -> None:
    set_current_page("transfers")
    repo = get_repo(); user = current_user()
    rid = current_id()
    if rid:
        _detail(repo, user, rid); return
    st.title("طلبات نقل المرضى")
    service = MentorService(repo); lk = name_lookups(repo)
    status = st.radio("الحالة", ["قيد الانتظار", "مرفوض", "الكل"], horizontal=True, key="tr_status")
    rows = service.transfer_requests(user, None if status == "الكل" else status)
    selectable_table(list(reversed(rows)), "transfer", "Mentor_Assignment_ID",
                     ["Patient_ID", "Mentor_ID", "Status", "Assigned_At", "Assigned_By", "Change_Reason"], lk,
                     key="tr_list", empty_text="لا توجد طلبات نقل")


def _detail(repo, user, rid: str) -> None:
    back_button("transfer", "transfers")
    req = repo.get("إسناد المرشد", rid)
    if not req:
        st.error("الطلب غير موجود"); return
    patient = repo.get("Patients", req.get("Patient_ID"))
    if not (user.is_admin or str(req.get("Mentor_ID")) == user.mentor_id or can_view_patient(user, patient, repo)):
        st.error("لا تملك صلاحية عرض هذا الطلب"); return
    lk = name_lookups(repo)
    current = MentorService(repo).active_primary_assignment(str(req.get("Patient_ID")))
    hero("طلب نقل مريض" if str(req.get("Source", "")).startswith("احالة") else "إسناد مرشد",
         f"المريض: {lk['Patient_ID'].get(str(req.get('Patient_ID')), req.get('Patient_ID'))}",
         [("الحالة", req.get("Status"))])
    info = {"Patient_ID": req.get("Patient_ID"),
            "المرشد الحالي": lk["Mentor_ID"].get(str(current.get("Mentor_ID")), "") if current and str(current.get("Mentor_Assignment_ID")) != rid else "",
            "Mentor_ID": req.get("Mentor_ID"), "Assigned_At": req.get("Assigned_At"), "Assigned_By": req.get("Assigned_By"),
            "Change_Reason": req.get("Change_Reason"), "Ended_At": req.get("Ended_At"),
            "Rejected_By": req.get("Rejected_By", ""), "Rejection_Reason": req.get("Rejection_Reason", "")}
    field_links(info, lk, key=f"tr_{rid}", labels={"Mentor_ID": "المرشد المطلوب النقل إليه", "Assigned_At": "تاريخ الطلب",
                                                   "Assigned_By": "مقدم الطلب", "Change_Reason": "سبب النقل",
                                                   "Ended_At": "تاريخ الإغلاق"})
    if str(req.get("Status")) != PENDING_ASSIGNMENT:
        return
    st.markdown("#### الإجراء المطلوب الآن")
    if not can_decide_transfer(user, req):
        st.info("القرار للمرشد المطلوب النقل إليه أو لمدير النظام."); return
    service = MentorService(repo)
    c1, c2 = st.columns(2)
    with c1:
        st.caption("عند القبول يُنهى الإسناد السابق ويصبح هذا الإسناد أساسيًا ونشطًا.")
        if st.button("قبول النقل", type="primary", key=f"acc_{rid}", use_container_width=True):
            try:
                service.accept_transfer(rid, user); st.success("تم نقل المريض"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
    with c2:
        reason = st.text_input("سبب الرفض (اختياري)", key=f"rr_{rid}")
        if st.button("رفض النقل", key=f"rej_{rid}", use_container_width=True):
            try:
                service.reject_transfer(rid, user, reason); st.success("تم رفض الطلب؛ لم يتغير المرشد الأساسي"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
