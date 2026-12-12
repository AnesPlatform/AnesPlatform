"""الجلسات: قائمة قابلة للنقر + تفاصيل الجلسة.

تفاصيل الجلسة تعرض البيانات مرة واحدة، ثم «الإجراء المطلوب الآن» بالإجراءات الصالحة فقط
كما تحددها آلة الحالات (services/session_state_service.py) — لا شروط متناثرة هنا.
"""
from __future__ import annotations

import streamlit as st

from config.settings import SESSION_COMPLETED
from core.context import current_user, get_repo
from core.errors import AnesError
from services.audit_service import AuditService
from services.mentor_service import MentorService
from services.permission_service import can_view_session, executing_mentor_id, is_delegated
from services.session_meta import is_first_session, visible_notes
from services.session_service import SessionService
from services import session_state_service as ssm
from ui.components import field_links, hero, name_lookups, selectable_table, show_table
from ui.labels import value
from ui.navigation import back_button, current_id, open_record, set_current_page
from ui.workflow_widgets import first_session_steps

WAITING_HINTS = {
    "بانتظار موافقة المريض": "بانتظار تأكيد المريض للموعد (يسجله مدير النظام).",
    "بانتظار تأكيد المرشد": "بانتظار تأكيد المرشد المنفذ للموعد.",
    "مؤكد": "الموعد مؤكد؛ يبدأ الجلسة المرشد المنفذ.",
    "محالة - بانتظار تحديد الموعد": "بانتظار تحديد الموعد من المرشد المحال إليه.",
    "قيد التنفيذ": "الجلسة قيد التنفيذ لدى المرشد المنفذ.",
    "مكتملة": "اكتملت الجلسة.",
    "ملغاة": "الجلسة ملغاة.",
}


def render() -> None:
    set_current_page("sessions")
    repo = get_repo(); user = current_user()
    sid = current_id()
    if sid:
        _detail(repo, user, sid)
    else:
        _list(repo, user)


def _list(repo, user) -> None:
    st.title("الجلسات")
    service = SessionService(repo); lk = name_lookups(repo)
    rows = service.visible_sessions(user)
    statuses = sorted({str(r.get("Session_Status")) for r in rows if str(r.get("Session_Status", "")).strip()})
    c1, c2 = st.columns([1, 1])
    status = c1.selectbox("الحالة", ["الكل", "تحتاج إجراءً مني", *statuses], key="sess_status")
    hide_done = c2.toggle("إخفاء المكتملة والملغاة", value=True, key="sess_hide_done")
    if status == "تحتاج إجراءً مني":
        rows = [r for r in rows if [a for a in service.actions_for(r, user) if a not in {"cancel", "delegate"}]]
    elif status != "الكل":
        rows = [r for r in rows if str(r.get("Session_Status")) == status]
    if hide_done and status not in {"مكتملة", "ملغاة"}:
        rows = [r for r in rows if str(r.get("Session_Status")) not in {"مكتملة", "ملغاة"}]
    selectable_table(list(reversed(rows)), "session", "Support_Session_Record_ID",
                     ["Patient_ID", "Plan_Session_ID", "Session_Date", "Scheduled_Start_At", "Delivery_Mode",
                      "Session_Status", "Mentor_ID", "Delegated_To_Mentor_ID"], lk,
                     key="sessions_list", empty_text="لا توجد جلسات مطابقة")


def _detail(repo, user, sid: str) -> None:
    back_button("session", "sessions")
    service = SessionService(repo)
    s = repo.get("سجل جلسات الدعم", sid)
    if not s or not can_view_session(user, s):
        st.error("الجلسة غير موجودة أو لا تملك صلاحية عرضها"); return
    lk = name_lookups(repo)
    first = is_first_session(s)
    title = "الجلسة الأولى" if first else lk["Plan_Session_ID"].get(str(s.get("Plan_Session_ID")), "جلسة دعم")
    patient_name = lk["Patient_ID"].get(str(s.get("Patient_ID")), s.get("Patient_ID"))
    badges = [("الحالة", s.get("Session_Status"))]
    if is_delegated(s):
        badges.append(("الإحالة", s.get("Delegation_Status")))
    hero(title, f"المريض: {patient_name}", badges)

    # البيانات مرة واحدة فقط
    info = {
        "Patient_ID": s.get("Patient_ID"),
        "Plan_Assignment_ID": s.get("Plan_Assignment_ID"),
        "Plan_Session_ID": s.get("Plan_Session_ID"),
        "Mentor_ID": s.get("Mentor_ID"),
        "Delegated_To_Mentor_ID": s.get("Delegated_To_Mentor_ID") if is_delegated(s) or str(s.get("Delegated_To_Mentor_ID", "")).strip() else "",
        "Session_Date": s.get("Session_Date"),
        "Scheduled_Start_At": s.get("Scheduled_Start_At"),
        "Delivery_Mode": s.get("Delivery_Mode"),
        "Facility_ID": s.get("Facility_ID") if s.get("Delivery_Mode") == "حضوري" else "",
        "Slot_ID": s.get("Slot_ID"),
        "Actual_Start_At": s.get("Actual_Start_At"),
        "Actual_End_At": s.get("Actual_End_At"),
        "Duration_Minutes": s.get("Duration_Minutes"),
        "Delegation_Reason": s.get("Delegation_Reason") if is_delegated(s) else "",
        "Next_Session_Due_Date": s.get("Next_Session_Due_Date"),
    }
    lk_exec = dict(lk)
    field_links(info, lk_exec, key=f"sd_{sid}", labels={
        "Plan_Assignment_ID": "الخطة", "Mentor_ID": "المرشد الأصلي (صاحب الجلسة)" if is_delegated(s) else "المرشد",
        "Slot_ID": "الموعد المحجوز", "Scheduled_Start_At": "الوقت"})
    st.caption(f"منفذ الجلسة: {lk['Mentor_ID'].get(executing_mentor_id(s), executing_mentor_id(s) or '—')}")
    if str(s.get("Session_Documentation", "")).strip() and str(s.get("Session_Status")) == SESSION_COMPLETED:
        with st.container(border=True):
            st.markdown("**ملخص الجلسة**"); st.write(s.get("Session_Documentation"))
    if visible_notes(s):
        st.caption(f"ملاحظات: {visible_notes(s)}")

    st.markdown("#### الإجراء المطلوب الآن")
    actions = service.actions_for(s, user)
    if first and str(s.get("Session_Status")) == "قيد التنفيذ":
        first_session_steps(repo, user, s)
        actions = [a for a in actions if a not in {"consent", "baseline", "summary", "complete"}]
    elif not [a for a in actions if a not in {"cancel", "delegate"}]:
        hint = WAITING_HINTS.get(str(s.get("Session_Status")), "لا يوجد إجراء مطلوب منك الآن.")
        if is_delegated(s) and user.mentor_id and user.mentor_id != executing_mentor_id(s):
            hint += " الجلسة محالة؛ المرشد المحال إليه هو من يحدد الموعد ويبدأ الجلسة."
        st.info(hint)
    _render_actions(repo, user, service, s, actions, lk)

    with st.expander("سجل إجراءات الجلسة"):
        show_table(list(reversed(AuditService(repo).entries(entity_id=sid))),
                   ["Performed_At", "Action", "Old_Status", "New_Status", "Performed_By", "Details"],
                   empty_text="لا توجد إجراءات مسجلة")


def _run(fn, *args, ok: str = "تم") -> None:
    try:
        fn(*args); st.toast(ok); st.rerun()
    except AnesError as exc:
        st.error(str(exc))


def _render_actions(repo, user, service: SessionService, s: dict, actions: list[str], lk) -> None:
    sid = str(s.get("Support_Session_Record_ID"))
    if "patient_confirm" in actions:
        c1, c2 = st.columns(2)
        if c1.button("تأكيد المريض للموعد", type="primary", key=f"pc_{sid}", use_container_width=True):
            _run(service.patient_confirm, sid, user, ok="تم تأكيد الموعد")
        if c2.button("الموعد غير مناسب للمريض", key=f"pu_{sid}", use_container_width=True):
            _run(service.mark_patient_unsuitable, sid, user, ok="تم تحرير الموعد لإعادة الجدولة")
    if "mentor_confirm" in actions:
        c1, c2 = st.columns(2)
        if c1.button("تأكيد الموعد", type="primary", key=f"mc_{sid}", use_container_width=True):
            _run(service.mentor_confirm, sid, user, ok="تم تأكيد الموعد")
        if c2.button("الموعد غير مناسب", key=f"mu_{sid}", use_container_width=True):
            _run(service.mark_mentor_unsuitable, sid, user, ok="تم تحرير الموعد")
    if "schedule" in actions or "schedule_delegated" in actions:
        _schedule_form(repo, user, service, s, delegated="schedule_delegated" in actions)
    if "start" in actions:
        if st.button("بدء الجلسة", type="primary", key=f"start_{sid}", use_container_width=True):
            _run(service.start, sid, user, ok="بدأت الجلسة")
    if "summary" in actions:
        with st.form(f"summary_{sid}"):
            doc = st.text_area("ملخص الجلسة", value=str(s.get("Session_Documentation", "")), height=160)
            if st.form_submit_button("حفظ الملخص"):
                try:
                    service.save_summary(sid, user, doc); st.toast("تم حفظ الملخص"); st.rerun()
                except AnesError as exc:
                    st.error(str(exc))
    if "complete" in actions:
        missing = ssm.completion_requirements(s)
        if missing:
            st.caption("لإكمال الجلسة يلزم: " + "، ".join(missing))
        else:
            nxt = service.plans.next_after(str(s.get("Plan_ID", "")), str(s.get("Plan_Session_ID", "")))
            with st.form(f"complete_{sid}"):
                followup, mode = None, ""
                if nxt:
                    st.write(f"الجلسة التالية في الخطة: **{nxt.get('عنوان الجلسة')}** (تُنشأ مرة واحدة وتُسند للمرشد الأساسي)")
                    followup = st.number_input("الجلسة التالية بعد كم يوم؟", min_value=1, max_value=60, value=5)
                    mode = st.radio("طريقة الجلسة التالية", ["حضوري", "عن بعد"], horizontal=True)
                else:
                    st.write("هذه آخر جلسة في الخطة.")
                if st.form_submit_button("تأكيد اكتمال الجلسة", type="primary"):
                    try:
                        out = service.complete(sid, user, followup_days=int(followup) if followup else None, next_delivery_mode=mode)
                        st.toast(f"اكتملت الجلسة ({out.get('duration_minutes')} دقيقة)")
                        if out.get("next_session_id"):
                            open_record("session", out["next_session_id"])
                        st.rerun()
                    except AnesError as exc:
                        st.error(str(exc))
    if "delegate" in actions:
        with st.expander("إحالة الجلسة إلى مرشد آخر"):
            mentors = [m for m in MentorService(repo).mentors(active_only=True) if str(m.get("Mentor_ID")) != str(s.get("Mentor_ID"))]
            if not mentors:
                st.info("لا يوجد مرشد آخر")
            else:
                with st.form(f"delegate_{sid}"):
                    to = st.selectbox("إحالة إلى", [str(m.get("Mentor_ID")) for m in mentors], format_func=lambda x: lk["Mentor_ID"].get(x, x))
                    reason = st.text_area("سبب الإحالة")
                    st.caption("يبقى المرشد الأصلي صاحب الجلسة، ويحدد المحال إليه الموعد من توافره.")
                    if st.form_submit_button("إحالة", type="primary"):
                        try:
                            service.delegate(sid, to, user, reason); st.toast("تمت الإحالة"); st.rerun()
                        except AnesError as exc:
                            st.error(str(exc))
    if "cancel" in actions:
        with st.expander("إلغاء الجلسة"):
            reason = st.text_input("سبب الإلغاء", key=f"cr_{sid}")
            sure = st.checkbox("أؤكد إلغاء الجلسة وتحرير موعدها", key=f"cs_{sid}")
            if st.button("إلغاء الجلسة", key=f"cb_{sid}", disabled=not sure):
                try:
                    service.cancel(sid, user, reason); st.toast("أُلغيت الجلسة"); st.rerun()
                except AnesError as exc:
                    st.error(str(exc))


def _schedule_form(repo, user, service: SessionService, s: dict, *, delegated: bool) -> None:
    sid = str(s.get("Support_Session_Record_ID"))
    patient = repo.get("Patients", s.get("Patient_ID")) or {}
    provider = executing_mentor_id(s)
    lk = name_lookups(repo)
    with st.container(border=True):
        st.markdown("**تحديد موعد الجلسة المحالة**" if delegated else "**تحديد موعد الجلسة**")
        st.caption(f"المواعيد من توافر: {lk['Mentor_ID'].get(provider, provider)}")
        mode = st.radio("طريقة التقديم", ["حضوري", "عن بعد"], horizontal=True, key=f"sm_{sid}",
                        index=0 if str(s.get("Delivery_Mode") or "حضوري") == "حضوري" else 1)
        slots = service.scheduling.available_slots(provider, mode, str(patient.get("Facility_ID", "")), include_booking_id=sid)
        if not slots:
            st.warning("لا توجد مواعيد متاحة مطابقة. أضف توافرًا من صفحة «توافر المرشدين».")
            return
        ids = [str(x.get("Slot_ID")) for x in slots]
        labels = {str(x.get("Slot_ID")): f"{x.get('Slot_Date')} — {str(x.get('Slot_Time'))[:5]}" for x in slots}
        slot_id = st.selectbox("الموعد", ids, format_func=lambda x: labels.get(x, x), key=f"ss_{sid}_{mode}")
        if st.button("اعتماد الموعد", type="primary", key=f"sb_{sid}"):
            try:
                service.schedule(sid, mode, slot_id, user); st.toast("تم حجز الموعد؛ بانتظار موافقة المريض"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
