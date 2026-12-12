"""مكونات سير العمل المشتركة بين ملف المريض وتفاصيل الجلسة (لا منطق أعمال هنا)."""
from __future__ import annotations

import streamlit as st

from core.errors import AnesError
from services.indicator_service import IndicatorService
from services.patient_rules import PatientRules
from services.session_meta import read_meta
from services.session_service import SessionService
from services import session_state_service as ssm
from ui.components import name_lookups, show_result
from ui.labels import indicator_name


def indicator_form(repo, user, assessment_id: str, *, key: str) -> bool:
    """قياس مؤشرات واحد: اختيار المؤشر أولًا ثم أسئلته غير المجابة فقط. يعيد True عند اكتماله."""
    service = IndicatorService(repo)
    definitions = service.definitions()
    names = {str(d.get("Indicator_Code")): indicator_name(str(d.get("Indicator_Code")), definitions) for d in definitions}
    progress = service.progress(assessment_id)
    codes = [c for c in names if c in progress] or list(progress)

    def _label(code: str) -> str:
        done, total = progress.get(code, (0, 0))
        return f"{names.get(code, code)} — {'✓ مكتمل' if total and done >= total else f'{done} من {total}'}"

    sel_key = f"ind_code_{key}_{assessment_id}"
    first_open = next((c for c in codes if progress[c][0] < progress[c][1]), None)
    if st.session_state.pop(f"{sel_key}_advance", False) or sel_key not in st.session_state:
        st.session_state[sel_key] = first_open or codes[0]
    code = st.selectbox("اختر المؤشر", codes, format_func=_label, key=sel_key)
    questions = service.questions(code)
    saved = service.answers_map(assessment_id)
    done, total = progress.get(code, (0, len(questions)))
    edit = st.toggle("عرض الأسئلة المجابة لتعديلها", key=f"edit_{sel_key}_{code}") if done else False
    shown = [q for q in questions if edit or str(q.get("Question_Code")) not in saved]
    if not questions:
        st.warning("لا توجد أسئلة مسجلة لهذا المؤشر في «أسئلة المؤشرات»")
    elif not shown:
        st.success(f"تمت الإجابة عن جميع أسئلة «{names.get(code, code)}»")
    else:
        with st.form(f"ind_form_{key}_{assessment_id}_{code}_{int(edit)}"):
            st.caption("اختر درجة من 1 إلى 5 لكل سؤال")
            responses = {}
            for q in shown:
                qc = str(q.get("Question_Code")); prev = saved.get(qc)
                responses[qc] = st.radio(f"{q.get('رقم السؤال') or ''}. {q.get('نص السؤال')}", [1, 2, 3, 4, 5],
                                         index=(prev - 1) if prev in {1, 2, 3, 4, 5} else None, horizontal=True,
                                         key=f"q_{key}_{assessment_id}_{qc}")
            ok = st.form_submit_button("حفظ إجابات هذا المؤشر", type="primary")
        if ok:
            answered = {**{k: v for k, v in saved.items() if k in {str(q.get('Question_Code')) for q in questions}},
                        **{k: int(v) for k, v in responses.items() if v is not None}}
            try:
                service.save_indicator_answers(assessment_id, code, answered)
                st.session_state[f"{sel_key}_advance"] = True
                st.toast(f"تم حفظ إجابات «{names.get(code, code)}»")
                st.rerun()
            except AnesError as exc:
                st.error(str(exc))
    complete_n = sum(1 for c in codes if progress[c][1] and progress[c][0] >= progress[c][1])
    st.progress(complete_n / max(1, len(codes)), text=f"المؤشرات المكتملة: {complete_n} من {len(codes)}")
    return service.is_complete(assessment_id)


def _step(title: str, state: str, note: str = "") -> None:
    icon = {"done": "✓", "current": "●", "todo": "○"}[state]
    st.markdown(f'<div class="anes-step {state}"><b>{icon} {title}</b> <span class="anes-muted">{note}</span></div>',
                unsafe_allow_html=True)


def first_session_steps(repo, user, session: dict) -> None:
    """خطوات الجلسة الأولى بالترتيب: الموافقة ← المقياس القبلي ← الملخص ← الإنهاء."""
    sessions = SessionService(repo); ind = IndicatorService(repo); rules = PatientRules(repo)
    sid = str(session.get("Support_Session_Record_ID")); pid = str(session.get("Patient_ID"))
    meta = read_meta(session)
    can_act = ssm.can_write_summary(session, user)
    consent = meta.get("Patient_Consent") == "نعم"
    bid = meta.get("Baseline_Assessment_ID", "")
    baseline_done = bool(bid) and bid in {str(a.get("Assessment_ID")) for a in rules.completed_baselines(pid)}
    has_summary = bool(str(session.get("Session_Documentation", "")).strip())

    _step("1. موافقة المريض على تقديم الخدمة", "done" if consent else "current")
    if can_act and not consent:
        with st.container(border=True):
            st.write("أقرّ المريض بالموافقة على تلقي خدمة الدعم الديني والروحي بعد شرح طبيعتها وسرية بياناته.")
            c1, c2 = st.columns(2)
            if c1.button("تسجيل موافقة المريض", type="primary", key=f"consent_yes_{sid}"):
                sessions.record_consent(sid, user, True); st.rerun()
            if c2.button("المريض لم يوافق", key=f"consent_no_{sid}"):
                sessions.record_consent(sid, user, False); st.rerun()
            if meta.get("Patient_Consent") == "لا":
                st.warning("سُجّل عدم موافقة المريض؛ لا يمكن متابعة المقياس القبلي.")

    _step("2. المقياس القبلي", "done" if baseline_done else ("current" if consent else "todo"))
    if can_act and consent and not baseline_done:
        with st.container(border=True):
            try:
                if not bid or bid not in {str(a.get("Assessment_ID")) for a in repo.rows("سجل الإجابات")}:
                    bid = ind.start_assessment(pid, "قبلي", user, session_id=sid)
                    sessions.link_baseline(sid, bid)
                complete = indicator_form(repo, user, bid, key=f"first_{sid}")
                if complete and st.button("حساب نتيجة المقياس القبلي", type="primary", key=f"calc_{sid}"):
                    result = ind.calculate(bid)
                    st.session_state[f"baseline_result_{sid}"] = result
                    st.rerun()
            except AnesError as exc:
                st.error(str(exc))
    res = st.session_state.get(f"baseline_result_{sid}")
    if baseline_done and res:
        with st.expander("نتيجة المقياس القبلي", expanded=False):
            show_result(res, lookups=name_lookups(repo), hide=["Assessment_ID"])

    _step("3. ملخص الجلسة", "done" if has_summary else ("current" if baseline_done else "todo"),
          "الحفظ منفصل عن الإنهاء")
    if can_act and baseline_done:
        with st.form(f"summary_first_{sid}"):
            doc = st.text_area("ملخص الجلسة", value=str(session.get("Session_Documentation", "")), height=150)
            if st.form_submit_button("حفظ الملخص"):
                try:
                    sessions.save_summary(sid, user, doc); st.toast("تم حفظ الملخص"); st.rerun()
                except AnesError as exc:
                    st.error(str(exc))

    missing = ssm.first_session_requirements(session, baseline_done)
    _step("4. إنهاء الجلسة الأولى", "todo" if missing else "current",
          ("المتبقي: " + "، ".join(missing)) if missing else "جاهزة للإنهاء")
    if can_act and not missing:
        if st.button("إنهاء الجلسة الأولى", type="primary", key=f"complete_first_{sid}"):
            try:
                out = sessions.complete(sid, user)
                st.session_state.pop(f"baseline_result_{sid}", None)
                st.success(f"اكتملت الجلسة الأولى (المدة: {out.get('duration_minutes')} دقيقة). فُتحت بقية رحلة المريض.")
                st.rerun()
            except AnesError as exc:
                st.error(str(exc))
