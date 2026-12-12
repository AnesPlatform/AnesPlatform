"""صفحة تفاصيل عامة لأي سجل (قياس، نتيجة، طلب مقياس، تقييم مهني، توصية، زيارة، خطة مسندة، موعد...).

تفتح بمعرّف حقيقي: /record?type=assessment&id=...
"""
from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from core.errors import AnesError
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient, can_view_patient
from services.plan_service import PlanService
from services.session_service import SessionService
from ui.components import field_links, hero, name_lookups, selectable_table, show_table
from ui.entities import ENTITIES, resolve
from ui.navigation import back_button, current_id, open_record, set_current_page


def render() -> None:
    set_current_page("record")
    repo = get_repo(); user = current_user()
    entity = current_id("type"); rid = current_id("id")
    back_button("record")
    entity, spec = resolve(entity)
    if not spec or not rid:
        st.error("السجل المطلوب غير محدد"); return
    row = repo.get(spec["sheet"], rid, key_column=spec["key"])
    if not row:
        st.error("السجل غير موجود"); return
    patient = repo.get("Patients", row.get("Patient_ID")) if str(row.get("Patient_ID", "")).strip() else None
    if patient is not None and not can_view_patient(user, patient, repo):
        st.error("لا تملك صلاحية عرض هذا السجل"); return
    if entity == "slot" and not (user.is_admin or str(row.get("Provider_ID")) == user.mentor_id):
        st.error("لا تملك صلاحية عرض هذا الموعد"); return
    lk = name_lookups(repo)
    status = row.get("Status") or row.get("Assessment_Status") or row.get("Session_Status") or row.get("Send_Status") or ""
    sub = f"المريض: {lk['Patient_ID'].get(str(row.get('Patient_ID')), '')}" if patient else ""
    if entity == "plan_assignment":
        title = f"خطة: {lk['Plan_ID'].get(str(row.get('Plan_ID')), row.get('Plan_ID'))}"
    elif entity == "assessment":
        title = f"قياس المؤشرات — {row.get('Stage') or ''}"
    else:
        title = spec.get("title", "سجل")
    hero(title, sub, [("الحالة", status)] if status else [])
    field_links(row, lk, key=f"rec_{entity}_{rid}", skip={spec["key"]})

    if entity == "plan_assignment":
        _plan_assignment_actions(repo, user, row, patient)
    for title_r, ent, sheet, fk, cols in spec.get("relations", []):
        rows = [r for r in repo.rows(sheet) if str(r.get(fk, "")) == rid]
        st.markdown(f"#### {title_r} ({len(rows)})")
        if ent and rows:
            _, rspec = resolve(ent)
            id_col = "Plan_ID" if ent == "plan" else rspec.get("key", fk)
            selectable_table(rows, ent, id_col, cols, lk, key=f"rel_{entity}_{rid}_{sheet}")
        else:
            show_table(rows, cols, lk, empty_text="لا توجد سجلات")


def _plan_assignment_actions(repo, user, a: dict, patient) -> None:
    plans = PlanService(repo); rules = PatientRules(repo)
    aid = str(a.get("Assignment_ID"))
    done, total = rules.assignment_progress(a)
    st.progress(done / max(1, total), text=f"جلسات الخطة المكتملة: {done} من {total}")
    if not can_manage_patient(user, patient):
        return
    st.markdown("#### الإجراء المطلوب الآن")
    opts = plans.close_options(a)
    shown = False
    open_s = plans.open_session_for_assignment(aid)
    if open_s:
        shown = True
        if st.button("فتح الجلسة الحالية", type="primary", key=f"pa_open_{aid}"):
            open_record("session", open_s.get("Support_Session_Record_ID"))
    elif not rules.assignment_closed(a) and plans.allowed_next_session(str(a.get("Patient_ID")), aid):
        shown = True
        if st.button("تجهيز الجلسة التالية للحجز", type="primary", key=f"pa_next_{aid}"):
            try:
                open_record("session", SessionService(repo).ensure_open_session(aid, user))
            except AnesError as exc:
                st.error(str(exc))
    if not rules.assignment_closed(a) and rules.assignment_sessions_complete(a) and not opts["close"]:
        shown = True
        st.info("اكتملت جلسات الخطة؛ أجرِ المقياس البعدي من قسم «المؤشرات» في ملف المريض، ثم أغلق الخطة.")
    if opts["close"]:
        shown = True
        if st.button("إغلاق الخطة", type="primary", key=f"pa_close_{aid}"):
            try:
                plans.close_plan(aid, user); st.success("أُغلقت الخطة"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
    if opts["early"]:
        shown = True
        with st.expander("إغلاق مبكر (مسموح لهذه الخطة)"):
            reason = st.text_input("سبب الإغلاق المبكر", key=f"pa_er_{aid}")
            st.caption("تُلغى الجلسات غير المنفذة ويُحرر موعدها، ثم يُطلب المقياس البعدي.")
            if st.button("تأكيد الإغلاق المبكر", key=f"pa_eb_{aid}", disabled=not reason.strip()):
                try:
                    plans.close_plan(aid, user, early=True, reason=reason); st.success("أُغلقت الخطة مبكرًا"); st.rerun()
                except AnesError as exc:
                    st.error(str(exc))
    if rules.assignment_closed(a) and not str(a.get("Followup_Status", "")).strip():
        shown = True
        if st.button("بدء المتابعة بعد الخطة", type="primary", key=f"pa_fu_{aid}"):
            try:
                plans.start_followup(aid, user); st.success("بدأت المتابعة"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
    if not shown:
        st.info("لا يوجد إجراء مطلوب على هذه الخطة الآن.")
