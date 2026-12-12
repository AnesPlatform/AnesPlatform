"""صفحة المريض: مركز العمل. تعرض الخطوة التالية المسموحة فقط.

لا منطق أعمال هنا: كل قرار يأتي من JourneyService / PatientRules / permission_service.
لا تُستخدم st.tabs لأن Streamlit ينفذ محتوى كل التبويبات في كل إعادة تشغيل (استهلاك حصة Sheets)؛
الأقسام تُعرض بتنقل كسول (يُنفذ القسم المختار فقط).
"""
from __future__ import annotations

from datetime import date

import streamlit as st

from config.settings import FILE_CLOSED, LIFE_DECEASED, FILE_STATUS_OPTIONS, LIFE_STATUS_OPTIONS
from core.context import current_user, get_repo, get_whatsapp
from core.errors import AnesError
from services.audit_service import AuditService
from services.indicator_service import IndicatorService
from services.journey_service import JourneyService
from services.mentor_service import MentorService
from services.patient_rules import PatientRules
from services.patient_service import PatientService
from services.permission_service import can_manage_patient, can_request_transfer, can_update_patient_status, can_view_patient
from services.plan_service import PlanService
from services.prescription_service import PrescriptionService
from services.professional_assessment_service import ProfessionalAssessmentService
from services.session_service import SessionService
from services.specialized_scale_service import SpecializedScaleService, answer_options
from ui.components import (
    field_links, hero, name_lookups, related_records_panel, selectable_table, show_result, show_table,
)
from ui.entities import PATIENT_RELATIONS
from ui.labels import value
from ui.navigation import back_button, current_id, open_record, set_current_page
from ui.workflow_widgets import first_session_steps, indicator_form


def render() -> None:
    set_current_page("patients")
    repo = get_repo(); user = current_user()
    pid = current_id()
    if pid:
        _detail(repo, user, pid)
    else:
        _list(repo, user)


# ---------------------------------------------------------------------------
# القائمة
# ---------------------------------------------------------------------------
def _list(repo, user) -> None:
    st.title("المرضى")
    service = PatientService(repo)
    if user.is_admin:
        with st.expander("تسجيل مريض جديد"):
            _new_patient_form(repo, user, service)
    patients = service.visible_patients(user)
    c1, c2 = st.columns([2, 1])
    q = c1.text_input("بحث بالاسم أو الجوال", key="patient_search")
    status = c2.selectbox("حالة الملف", ["الكل", *FILE_STATUS_OPTIONS], key="patient_filter")
    if q:
        patients = [p for p in patients if q in str(p.get("الاسم", "")) or q in str(p.get("الجوال", ""))]
    if status != "الكل":
        patients = [p for p in patients if str(p.get("File_Status")) == status]
    journey = JourneyService(repo)
    rows = [{**p, "المرحلة": journey.stage(str(p.get("Patient_ID")))} for p in patients]
    selectable_table(rows, "patient", "Patient_ID",
                     ["الاسم", "الجوال", "المرحلة", "File_Status", "Life_Status", "Primary_Mentor_ID", "Facility_ID"],
                     name_lookups(repo), key="patients_list", empty_text="لا يوجد مرضى ضمن صلاحياتك")


def _new_patient_form(repo, user, service: PatientService) -> None:
    facilities = repo.rows("الجهات الصحية")
    fac_ids = [str(f.get("Facility_ID")) for f in facilities if str(f.get("Facility_ID", "")).strip()]
    lk = name_lookups(repo)
    mentors = MentorService(repo).mentors(active_only=True)
    mids = [str(m.get("Mentor_ID")) for m in mentors]
    with st.form("new_patient"):
        name = st.text_input("الاسم *")
        mobile = st.text_input("الجوال *")
        gender = st.selectbox("الجنس", ["ذكر", "أنثى"])
        facility = st.selectbox("المنشأة الصحية", [""] + fac_ids, format_func=lambda x: "— بدون —" if not x else lk["Facility_ID"].get(x, x))
        location_type = st.selectbox("مكان تواجد المريض", ["داخل المستشفى", "خارج المستشفى"])
        city = st.text_input("المدينة/المنطقة")
        mentor = st.selectbox("المرشد الأساسي", [""] + mids, format_func=lambda x: "— لاحقًا —" if not x else lk["Mentor_ID"].get(x, x))
        ok = st.form_submit_button("تسجيل المريض", type="primary")
    if ok:
        if not str(mobile).strip():
            st.error("الجوال مطلوب"); return
        try:
            pid = service.create_patient({"الاسم": name, "الجوال": mobile, "الجنس": gender, "Facility_ID": facility,
                                          "Patient_Location_Type": location_type, "المدينة/المنطقة": city}, created_by=user.email)
            if mentor:
                MentorService(repo).assign_primary(pid, mentor, user.email, source="تسجيل المريض")
            st.success("تم تسجيل المريض")
            open_record("patient", pid)
        except AnesError as exc:
            st.error(str(exc))


# ---------------------------------------------------------------------------
# التفاصيل
# ---------------------------------------------------------------------------
def _detail(repo, user, pid: str) -> None:
    patient = repo.get("Patients", pid)
    back_button("patient", "patients")
    if not patient or not can_view_patient(user, patient, repo):
        st.error("المريض غير موجود أو لا تملك صلاحية الوصول إلى ملفه"); return
    rules = PatientRules(repo); journey = JourneyService(repo); lk = name_lookups(repo)
    stage = journey.stage(pid)
    items = [("حالة الملف", patient.get("File_Status")), ("الحالة", patient.get("Life_Status"))]
    if str(patient.get("File_Status")) == FILE_CLOSED:
        items.append(("سبب الإغلاق", patient.get("Closure_Reason")))
    if str(patient.get("Life_Status")) == LIFE_DECEASED:
        items.append(("تاريخ الوفاة", patient.get("Death_Date")))
    items.append(("المرحلة", stage))
    mentor_name = lk["Mentor_ID"].get(str(patient.get("Primary_Mentor_ID")), "لم يُسند بعد")
    hero(str(patient.get("الاسم") or pid), f"المرشد الأساسي: {mentor_name}", items)

    # الإجراء المطلوب الآن
    actions = journey.get_patient_next_actions(pid, user)
    sec_key = f"patient_section_{pid}"
    st.markdown("#### الإجراء المطلوب الآن")
    here = st.session_state.get(sec_key)
    in_place = [a for a in actions if a.primary and here and (a.target or {}).get("section") == here]
    actions = [a for a in actions if a not in in_place]
    for a in in_place:
        st.info(f"⬇ {a.label} — أكمل في القسم أدناه. {a.hint}")
    infos = [a for a in actions if a.info_only]
    for a in infos:
        st.info(f"{a.label} — {a.hint}")
    actions = [a for a in actions if not a.info_only]
    if not actions:
        if not in_place and not infos:
            st.caption("لا يوجد إجراء مطلوب منك الآن في ملف هذا المريض.")
    else:
        primary = [a for a in actions if a.primary] or actions[:1]
        secondary = [a for a in actions if a not in primary]
        cols = st.columns(min(3, len(primary)))
        for i, a in enumerate(primary):
            with cols[i % len(cols)]:
                if st.button(a.label, type="primary", key=f"na_{pid}_{a.key}_{i}", use_container_width=True):
                    _go(a, sec_key)
                if a.hint:
                    st.caption(a.hint)
        if secondary:
            cols2 = st.columns(min(4, len(secondary)))
            for i, a in enumerate(secondary):
                if cols2[i % len(cols2)].button(a.label, key=f"na2_{pid}_{a.key}_{i}", use_container_width=True, help=a.hint or None):
                    _go(a, sec_key)

    sections = journey.allowed_sections(pid, user)
    if st.session_state.get(sec_key) not in sections:
        st.session_state[sec_key] = sections[0]
    section = st.radio("أقسام ملف المريض", sections, horizontal=True, key=sec_key, label_visibility="collapsed")
    st.divider()
    {
        "نظرة عامة": _overview, "الجلسة الأولى": _first_session, "الخطط والجلسات": _plans,
        "المؤشرات": _indicators, "المقاييس التخصصية": _special_scales, "التقييم المهني": _professional,
        "الوصفات الشرعية": _prescriptions, "الزيارات": _visits, "نقل المريض": _transfer,
        "تحديث الحالة": _status_update, "سجل الإجراءات": _audit,
    }[section](repo, user, patient)


def _go(action, sec_key: str) -> None:
    t = action.target or {}
    if t.get("entity"):
        open_record(t["entity"], t["id"])
    elif t.get("section"):
        st.session_state[sec_key] = t["section"]
        st.rerun()


# ---------------------------------------------------------------------------
def _overview(repo, user, patient) -> None:
    lk = name_lookups(repo)
    fields = ["الاسم", "الجوال", "الجنس", "Patient_Location_Type", "Facility_ID", "المدينة/المنطقة",
              "File_Status", "Life_Status", "Primary_Mentor_ID", "Mentor_Assigned_At", "Registered_At", "Contact_Channel"]
    if str(patient.get("File_Status")) == FILE_CLOSED:
        fields.append("Closure_Reason")
    if str(patient.get("Life_Status")) == LIFE_DECEASED:
        fields.append("Death_Date")
    field_links({k: patient.get(k, "") for k in fields}, lk, key=f"pov_{patient.get('Patient_ID')}")
    if user.is_admin and not str(patient.get("Primary_Mentor_ID", "")).strip():
        st.markdown("#### إسناد مرشد أساسي")
        mentors = MentorService(repo).mentors(active_only=True)
        mids = [str(m.get("Mentor_ID")) for m in mentors]
        with st.form("assign_primary"):
            mid = st.selectbox("المرشد", mids, format_func=lambda x: lk["Mentor_ID"].get(x, x))
            if st.form_submit_button("إسناد", type="primary"):
                try:
                    MentorService(repo).assign_primary(str(patient.get("Patient_ID")), mid, user.email, source="إسناد من الآدمن")
                    st.success("تم إسناد المرشد الأساسي"); st.rerun()
                except AnesError as exc:
                    st.error(str(exc))
    st.markdown("#### السجلات المرتبطة")
    related_records_panel(repo, PATIENT_RELATIONS, str(patient.get("Patient_ID")), lk, key=f"prel_{patient.get('Patient_ID')}")


def _first_session(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); rules = PatientRules(repo)
    s = rules.first_session_in_progress(pid) or rules.first_session(pid)
    if not s:
        if rules.patient_has_completed_baseline(pid):
            st.info("لدى المريض مقياس قبلي سابق (قبل اعتماد مسار الجلسة الأولى)."); return
        if not rules.patient_is_active(patient):
            st.warning(rules.inactive_reason(patient)); return
        if str(patient.get("Primary_Mentor_ID")) != user.mentor_id:
            st.info("يبدأ الجلسة الأولى المرشد الأساسي للمريض."); return
        st.write("الجلسة الأولى جلسة دعم فعلية تُسجَّل في «سجل جلسات الدعم»، وتتضمن بالترتيب: "
                 "موافقة المريض، ثم المقياس القبلي، ثم ملخص الجلسة.")
        mode = st.radio("طريقة التقديم", ["حضوري", "عن بعد"], horizontal=True, key=f"first_mode_{pid}")
        if st.button("بدء الجلسة الأولى", type="primary", key=f"start_first_{pid}"):
            try:
                SessionService(repo).start_first_session(pid, user, mode); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
        return
    lk = name_lookups(repo)
    st.markdown(f"**الحالة:** {value(s.get('Session_Status'))} — **بدأت:** {s.get('Actual_Start_At') or '—'}"
                + (f" — **انتهت:** {s.get('Actual_End_At')} — **المدة:** {s.get('Duration_Minutes') or '—'} دقيقة"
                   if str(s.get("Session_Status")) == "مكتملة" else ""))
    if str(s.get("Session_Status")) == "قيد التنفيذ":
        first_session_steps(repo, user, s)
    else:
        if str(s.get("Session_Documentation", "")).strip():
            st.markdown("**ملخص الجلسة**"); st.write(s.get("Session_Documentation"))
    if st.button("فتح سجل الجلسة", key=f"open_first_{pid}"):
        open_record("session", s.get("Support_Session_Record_ID"))


def _plans(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    plans = PlanService(repo); rules = PatientRules(repo); sessions = SessionService(repo, plans=plans)
    assignments = plans.assignments_for_patient(pid)
    rows = []
    for a in assignments:
        done, total = rules.assignment_progress(a)
        rows.append({**a, "التقدم": f"{done} من {total}"})
    st.markdown("#### الخطط المسندة")
    selectable_table(list(reversed(rows)), "plan_assignment", "Assignment_ID",
                     ["Plan_ID", "Plan_Role", "Status", "التقدم", "Start_Date", "End_Date", "Followup_Status"], lk,
                     key=f"pa_{pid}", empty_text="لا توجد خطط مسندة")
    # الجلسة الحالية لكل خطة نشطة
    for a in rules.active_assignments(pid):
        open_s = plans.open_session_for_assignment(str(a.get("Assignment_ID")))
        with st.container(border=True):
            st.markdown(f"**{lk['Plan_ID'].get(str(a.get('Plan_ID')), a.get('Plan_ID'))}**")
            if open_s:
                title = lk["Plan_Session_ID"].get(str(open_s.get("Plan_Session_ID")), open_s.get("Plan_Session_ID"))
                st.write(f"الجلسة الحالية: {title} — {value(open_s.get('Session_Status'))}")
                if st.button("فتح الجلسة", key=f"open_cur_{open_s.get('Support_Session_Record_ID')}", type="primary"):
                    open_record("session", open_s.get("Support_Session_Record_ID"))
            elif plans.allowed_next_session(pid, str(a.get("Assignment_ID"))) and can_manage_patient(user, patient):
                if st.button("تجهيز الجلسة التالية للحجز", key=f"ensure_{a.get('Assignment_ID')}"):
                    try:
                        sid = sessions.ensure_open_session(str(a.get("Assignment_ID")), user)
                        open_record("session", sid)
                    except AnesError as exc:
                        st.error(str(exc))
            else:
                st.caption("اكتملت جلسات هذه الخطة.")
    # إسناد خطة
    if can_manage_patient(user, patient) and rules.patient_is_eligible_for_support_session(pid):
        suggested = [str(s.get("Plan_ID")) for s in plans.suggested_plans(pid)]
        with st.expander("اختيار وإسناد خطة", expanded=not rules.active_assignments(pid)):
            if suggested:
                st.info("الخطط المقترحة من آخر مقياس: " + "، ".join(lk["Plan_ID"].get(p, p) for p in suggested))
            options = [str(p.get("Plan_ID")) for p in plans.plans()]
            options = sorted(options, key=lambda x: (x not in suggested, x))
            with st.form(f"assign_plan_{pid}"):
                plan_id = st.selectbox("الخطة", options, format_func=lambda x: ("⭐ " if x in suggested else "") + lk["Plan_ID"].get(x, x))
                start = st.date_input("تاريخ البداية", value=date.today())
                role = st.selectbox("دور الخطة", ["أساسية", "مساندة"])
                st.caption("عند الإسناد تُنشأ أول جلسة حضورية للخطة بدون موعد.")
                if st.form_submit_button("إسناد الخطة", type="primary"):
                    try:
                        plans.assign_plan(pid, plan_id, user, start, role)
                        st.success("تم إسناد الخطة وإنشاء أول جلسة"); st.rerun()
                    except AnesError as exc:
                        st.error(str(exc))
    st.markdown("#### جلسات المريض")
    selectable_table(list(reversed(sessions.sessions_for_patient(pid))), "session", "Support_Session_Record_ID",
                     ["Plan_ID", "Plan_Session_ID", "Session_Date", "Scheduled_Start_At", "Delivery_Mode", "Session_Status",
                      "Delegated_To_Mentor_ID"], lk, key=f"ps_{pid}", empty_text="لا توجد جلسات")


def _indicators(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo); rules = PatientRules(repo)
    ind = IndicatorService(repo)
    assessments = [a for a in repo.rows("سجل الإجابات") if str(a.get("Patient_ID")) == pid]
    results = {str(r.get("Assessment_ID")): r for r in repo.rows("نتائج المؤشرات")}
    rows = [{**a, **{k: v for k, v in results.get(str(a.get("Assessment_ID")), {}).items() if k != "Assessment_ID"},
             "الحالة": "محسوب" if str(a.get("Assessment_ID")) in results else "غير مكتمل"} for a in assessments]
    st.markdown("#### قياسات المؤشرات")
    selectable_table(list(reversed(rows)), "assessment", "Assessment_ID",
                     ["Stage", "Created_At", "الحالة", "Status IND-01", "Status IND-02", "Status IND-03", "Status IND-04", "Plan_ID"],
                     lk, key=f"ind_{pid}", empty_text="لا توجد قياسات")
    ok, reason = rules.post_assessment_allowed(pid)
    st.markdown("#### المقياس البعدي")
    if not ok:
        st.info(reason); return
    if not can_manage_patient(user, patient):
        st.info("يجريه المرشد الأساسي للمريض."); return
    open_post = next((a for a in reversed(assessments) if str(a.get("Stage")) == "بعدي" and str(a.get("Assessment_ID")) not in results), None)
    if not open_post:
        if st.button("بدء المقياس البعدي", type="primary", key=f"start_post_{pid}"):
            try:
                ind.start_assessment(pid, "بعدي", user); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
        return
    aid = str(open_post.get("Assessment_ID"))
    if indicator_form(repo, user, aid, key=f"post_{pid}"):
        if st.button("حساب نتيجة المقياس البعدي", type="primary", key=f"calc_post_{aid}"):
            try:
                show_result(ind.calculate(aid), lookups=lk, hide=["Assessment_ID"])
                st.success("تم حساب المقياس البعدي؛ يمكن الآن إغلاق الخطة من صفحتها.")
            except AnesError as exc:
                st.error(str(exc))


def _special_scales(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    service = SpecializedScaleService(repo)
    reqs = [r for r in repo.rows("طلبات المقاييس التخصصية") if str(r.get("Patient_ID")) == pid]
    selectable_table(list(reversed(reqs)), "scale_request", "Special_Request_ID",
                     ["Special_Scale_Code", "Mentor_ID", "Requested_At", "Completed_At", "Status"], lk,
                     key=f"spa_{pid}", empty_text="لا توجد مقاييس تخصصية")
    if not can_manage_patient(user, patient):
        return
    scales = [s for s in service.scales() if service.items(str(s.get("Special_Scale_Code")))]
    if not scales:
        st.info("لا توجد مقاييس تخصصية مفعلة"); return
    with st.expander("إجراء مقياس تخصصي"):
        codes = [str(s.get("Special_Scale_Code")) for s in scales]
        code = st.selectbox("المقياس", codes, format_func=lambda x: lk["Special_Scale_Code"].get(x, x), key=f"spa_code_{pid}")
        items = service.items(code)
        with st.form(f"spa_form_{pid}_{code}"):
            consent = st.checkbox("تم التحقق من موافقة المريض")
            answers = {}
            for item in items:
                answers[str(item.get("Special_Item_ID"))] = st.radio(
                    f"{item.get('رقم البند') or ''}. {item.get('نص البند')}", answer_options(code, item), horizontal=True,
                    key=f"spa_{pid}_{item.get('Special_Item_ID')}")
            ok = st.form_submit_button("حفظ وحساب", type="primary")
        if ok:
            try:
                rid = service.request(pid, user, code, consent)
                for item_id, ans in answers.items():
                    service.save_answer(rid, item_id, ans)
                show_result(service.calculate(rid), lookups=lk, hide=["Special_Result_ID", "Special_Request_ID"])
            except AnesError as exc:
                st.error(str(exc))


def _professional(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    service = ProfessionalAssessmentService(repo)
    apps = [r for r in repo.rows("تطبيقات التقييم المهني") if str(r.get("Patient_ID")) == pid]
    selectable_table(list(reversed(apps)), "professional", "Assessment_ID",
                     ["Tool_ID", "Assessment_Date", "Assessment_Status", "Assigned_Mentor_ID"], lk,
                     key=f"prof_{pid}", empty_text="لا توجد تقييمات مهنية")
    if not can_manage_patient(user, patient):
        return
    tools = service.tools()
    if not tools:
        st.info("لا توجد أدوات تقييم مهني مفعلة"); return
    with st.expander("إجراء تقييم مهني"):
        ids = [str(t.get("Tool_ID")) for t in tools]
        tool_id = st.selectbox("الأداة", ids, format_func=lambda x: lk["Tool_ID"].get(x, x), key=f"prof_tool_{pid}")
        questions = service.questions(tool_id); values = {}
        with st.form(f"prof_form_{pid}_{tool_id}"):
            consent = st.checkbox("تم التحقق من موافقة المريض")
            for q in questions:
                qid = str(q.get("Question_ID")); qtext = str(q.get("Question_Text")); options = str(q.get("Answer_Options", ""))
                if "مفتوح" in str(q.get("Answer_Type")) or not options:
                    values[qid] = (None, st.text_area(qtext, key=f"pt_{pid}_{qid}"))
                else:
                    parsed = []
                    for part in options.split("|"):
                        try:
                            parsed.append(int(part.strip().split(" ")[0]))
                        except ValueError:
                            pass
                    values[qid] = (st.radio(qtext, parsed or [1, 2, 3, 4, 5], horizontal=True, key=f"pn_{pid}_{qid}"), "")
            ok = st.form_submit_button("حفظ وحساب", type="primary")
        if ok:
            try:
                aid = service.start(pid, user, tool_id, consent_verified=consent)
                for qid, (num, text) in values.items():
                    service.save_answer(aid, qid, num, text)
                show_result(service.calculate(aid), lookups=lk, hide=["Result_ID", "Assessment_ID"])
            except AnesError as exc:
                st.error(str(exc))


def _prescriptions(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    recs = [r for r in repo.rows("توصيات الوصفات") if str(r.get("Patient_ID")) == pid]
    selectable_table(list(reversed(recs)), "recommendation", "Recommendation_ID",
                     ["Prescription_ID", "Mentor_ID", "Recommended_At", "Send_Status"], lk,
                     key=f"rx_{pid}", empty_text="لا توجد توصيات")
    if not (can_manage_patient(user, patient) and PatientRules(repo).patient_is_active(patient)):
        return
    service = PrescriptionService(repo, get_whatsapp()); rx = service.prescriptions()
    if not rx:
        return
    with st.expander("توصية بوصفة شرعية"):
        ids = [str(r.get("Prescription_ID")) for r in rx]
        selected = st.selectbox("الوصفة", ids, format_func=lambda x: lk["Prescription_ID"].get(x, x), key=f"rx_sel_{pid}")
        send = st.checkbox("إرسال إلى واتساب الآن", value=True, key=f"rx_send_{pid}")
        if st.button("تسجيل التوصية", type="primary", key=f"rx_btn_{pid}"):
            try:
                service.recommend(pid, selected, user, send_now=send); st.success("تم تسجيل التوصية"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))


def _visits(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    visits = [v for v in repo.rows("الزيارات") if str(v.get("Patient_ID")) == pid]
    selectable_table(list(reversed(visits)), "visit", "Visit_ID",
                     ["Visit_Start_At", "Mentor_ID", "Visit_Status", "Visit_Summary"], lk, key=f"vis_{pid}",
                     empty_text="لا توجد زيارات")
    if not (str(patient.get("Primary_Mentor_ID")) == user.mentor_id and PatientRules(repo).patient_is_active(patient)):
        return
    with st.form(f"visit_{pid}"):
        st.markdown("**بدء زيارة**")
        condition = st.text_area("حالة المريض")
        response = st.text_area("استجابة المريض")
        summary = st.text_area("ملخص الزيارة")
        if st.form_submit_button("تسجيل الزيارة", type="primary"):
            try:
                PatientService(repo).add_visit(pid, user, condition, response, summary)
                st.success("تم تسجيل الزيارة"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))


def _transfer(repo, user, patient) -> None:
    pid = str(patient.get("Patient_ID")); lk = name_lookups(repo)
    pending = [a for a in repo.rows("إسناد المرشد") if str(a.get("Patient_ID")) == pid and str(a.get("Status")) == "قيد الانتظار"]
    if pending:
        st.info(f"يوجد طلب نقل قيد الانتظار إلى {lk['Mentor_ID'].get(str(pending[0].get('Mentor_ID')), pending[0].get('Mentor_ID'))}.")
        if st.button("فتح الطلب", key=f"open_tr_{pid}"):
            open_record("transfer", pending[0].get("Mentor_Assignment_ID"))
        return
    if not can_request_transfer(user, patient):
        st.info("نقل المريض متاح للمرشد الأساسي أو مدير النظام"); return
    current = str(patient.get("Primary_Mentor_ID"))
    st.write(f"المرشد الحالي: **{lk['Mentor_ID'].get(current, current)}** — لا يتغير حتى يقبل المرشد الجديد الطلب.")
    mentors = [m for m in MentorService(repo).mentors(active_only=True) if str(m.get("Mentor_ID")) != current]
    if not mentors:
        st.info("لا يوجد مرشد آخر"); return
    with st.form(f"transfer_{pid}"):
        to_mid = st.selectbox("المرشد الجديد", [str(m.get("Mentor_ID")) for m in mentors], format_func=lambda x: lk["Mentor_ID"].get(x, x))
        reason = st.text_area("سبب النقل")
        if st.form_submit_button("إرسال طلب النقل", type="primary"):
            try:
                MentorService(repo).request_transfer(pid, to_mid, user, reason)
                st.success("تم إرسال طلب النقل"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))


def _status_update(repo, user, patient) -> None:
    """تحديث حالة المريض: الحقول المشروطة تظهر حسب الاختيار، والتحقق النهائي في طبقة الخدمة."""
    pid = str(patient.get("Patient_ID"))
    if not can_update_patient_status(user, patient):
        st.info("تحديث الحالة متاح لمدير النظام أو المرشد الأساسي"); return
    service = PatientService(repo)
    k = f"st_{pid}"
    name = st.text_input("اسم المريض", value=str(patient.get("الاسم", "")), key=f"{k}_name")
    loc_opts = ["داخل المستشفى", "خارج المستشفى"]
    cur_loc = str(patient.get("Patient_Location_Type", ""))
    location = st.selectbox("مكان تواجد المريض", loc_opts if cur_loc in loc_opts or not cur_loc else [cur_loc, *loc_opts],
                            index=(loc_opts.index(cur_loc) if cur_loc in loc_opts else 0), key=f"{k}_loc")
    c1, c2 = st.columns(2)
    cur_life = str(patient.get("Life_Status", "")) if str(patient.get("Life_Status", "")) in LIFE_STATUS_OPTIONS else LIFE_STATUS_OPTIONS[0]
    life = c2.selectbox("الحالة الحياتية", LIFE_STATUS_OPTIONS, index=LIFE_STATUS_OPTIONS.index(cur_life), key=f"{k}_life",
                        format_func=lambda x: "على قيد الحياة" if x == LIFE_STATUS_OPTIONS[0] else x)
    cur_file = str(patient.get("File_Status", "")) if str(patient.get("File_Status", "")) in FILE_STATUS_OPTIONS else FILE_STATUS_OPTIONS[0]
    default_file = FILE_CLOSED if life == LIFE_DECEASED else cur_file
    file_status = c1.selectbox("حالة الملف", FILE_STATUS_OPTIONS, index=FILE_STATUS_OPTIONS.index(default_file), key=f"{k}_file_{life}")
    closure, death = "", None
    if file_status == FILE_CLOSED:
        existing = service.closure_reason_values()
        default_reason = str(patient.get("Closure_Reason", "")) or (service.default_death_closure_reason() if life == LIFE_DECEASED else "")
        closure = st.text_input("سبب الإغلاق *", value=default_reason, key=f"{k}_closure_{life}",
                                help=("قيم مستخدمة سابقًا: " + "، ".join(existing)) if existing else None)
    if life == LIFE_DECEASED:
        from core.utils import parse_date
        death = st.date_input("تاريخ الوفاة *", value=parse_date(patient.get("Death_Date")) or date.today(),
                              max_value=date.today(), key=f"{k}_death")
    confirm_reopen = confirm_death = False
    if str(patient.get("File_Status")) == FILE_CLOSED and file_status != FILE_CLOSED and str(patient.get("Closure_Reason", "")).strip():
        confirm_reopen = st.checkbox(f"أؤكد إعادة فتح الملف ومسح سبب الإغلاق السابق «{patient.get('Closure_Reason')}» (يُحفظ في سجل التدقيق)",
                                     key=f"{k}_reopen")
    if str(patient.get("Life_Status")) == LIFE_DECEASED and life != LIFE_DECEASED:
        confirm_death = st.checkbox(f"أؤكد تصحيح حالة الوفاة ومسح تاريخ الوفاة {patient.get('Death_Date') or ''} (يُحفظ في سجل التدقيق)",
                                    key=f"{k}_death_fix")
    if st.button("حفظ تحديث الحالة", type="primary", key=f"{k}_save"):
        try:
            diff = service.update_status(pid, user, {"الاسم": name, "Patient_Location_Type": location, "File_Status": file_status,
                                                     "Life_Status": life, "Closure_Reason": closure, "Death_Date": death},
                                         confirm_reopen=confirm_reopen, confirm_death_correction=confirm_death)
            st.success("تم تحديث حالة المريض" if diff else "لا توجد تغييرات"); st.rerun()
        except AnesError as exc:
            st.error(str(exc))


def _audit(repo, user, patient) -> None:
    rows = AuditService(repo).entries(patient_id=str(patient.get("Patient_ID")))
    if not repo.has_sheet("سجل التدقيق"):
        st.warning("ورقة «سجل التدقيق» غير موجودة بعد؛ الإجراءات تُسجل مؤقتًا في الذاكرة. راجع الترحيل في صفحة إدارة البيانات.")
    show_table(list(reversed(rows)), ["Performed_At", "Action", "Old_Status", "New_Status", "Performed_By", "Details"],
               empty_text="لا توجد إجراءات مسجلة")
