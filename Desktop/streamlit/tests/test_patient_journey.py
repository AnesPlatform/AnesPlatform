"""اختبارات سير العمل لرحلة المريض كاملة (البند 30 والبند 34 من المتطلبات)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from core.errors import PermissionDenied, ValidationError
from database.migrations import AUDIT_SHEET
from services import session_state_service as ssm
from services.indicator_service import IndicatorService
from services.journey_service import JourneyService, get_patient_next_actions
from services.mentor_service import MentorService
from services.patient_rules import PatientRules, patient_has_completed_baseline, patient_is_eligible_for_support_session
from services.patient_service import PatientService, validate_patient_status_update
from services.plan_service import PlanService
from services.professional_assessment_service import ProfessionalAssessmentService
from services.session_meta import read_meta
from services.session_service import SessionService, compute_duration_minutes
from services.specialized_scale_service import SpecializedScaleService
from tests.factory import ADMIN, M1, M2, M3, world

SESS = "سجل جلسات الدعم"
# إجابات تجعل «الألم الروحي» احتياجًا واضحًا فقط ⇒ PL1
PL1_ANSWERS = {"IND-01": 5, "IND-02": 1, "IND-03": 5, "IND-04": 5}


def answer_all(ind: IndicatorService, aid: str, values=PL1_ANSWERS):
    for code, v in values.items():
        ind.save_indicator_answers(aid, code, {q["Question_Code"]: v for q in ind.questions(code)})


def do_first_session(repo, *, summary="تعارف وتقييم أولي"):
    sessions = SessionService(repo)
    ind = IndicatorService(repo)
    sid = sessions.start_first_session("P1", M1, "حضوري")
    sessions.record_consent(sid, M1, True)
    aid = ind.start_assessment("P1", "قبلي", M1, session_id=sid)
    sessions.link_baseline(sid, aid)
    answer_all(ind, aid)
    ind.calculate(aid)
    sessions.save_summary(sid, M1, summary)
    sessions.complete(sid, M1)
    return sid, aid


def assign_pl1(repo):
    aid = PlanService(repo).assign_plan("P1", "PL1", M1)
    sid = SessionService(repo).open_session_for_assignment(aid)["Support_Session_Record_ID"]
    return aid, sid


def book_and_confirm(repo, sid, user=M1, mode="حضوري"):
    sessions = SessionService(repo)
    s = sessions.get(sid)
    provider = s.get("Delegated_To_Mentor_ID") if s.get("Delegation_Status") == "محالة" else s.get("Mentor_ID")
    slot = sessions.scheduling.available_slots(provider, mode, "F1")[0]
    sessions.schedule(sid, mode, slot["Slot_ID"], user)
    sessions.patient_confirm(sid, ADMIN)
    return slot["Slot_ID"]


def run_session(repo, sid, user=M1, followup_days=None):
    sessions = SessionService(repo)
    sessions.start(sid, user)
    sessions.save_summary(sid, user, "ملخص الجلسة")
    return sessions.complete(sid, user, followup_days=followup_days)


# ---------------------------------------------------------------------------
# 1) المريض الجديد والبوابة المركزية
# ---------------------------------------------------------------------------
def test_new_patient_cannot_do_any_assessment_before_baseline():
    repo = world()
    assert not patient_has_completed_baseline(repo, "P1")
    with pytest.raises(ValidationError):
        IndicatorService(repo).start_assessment("P1", "قبلي", M1)          # قبلي خارج الجلسة الأولى
    with pytest.raises(ValidationError):
        IndicatorService(repo).start_assessment("P1", "بعدي", M1)
    with pytest.raises(ValidationError):
        SpecializedScaleService(repo).request("P1", M1, "SPA-05", consent_checked=True)
    with pytest.raises(ValidationError):
        ProfessionalAssessmentService(repo).start("P1", M1, "FACIT-SP12", consent_verified=True)
    with pytest.raises(ValidationError):
        PlanService(repo).assign_plan("P1", "PL1", M1)
    with pytest.raises(ValidationError):
        MentorService(repo).request_transfer("P1", "M2", M1)
    assert not patient_is_eligible_for_support_session(repo, "P1")


def test_new_patient_next_actions_show_only_first_session_or_visit():
    repo = world()
    keys = [a.key for a in get_patient_next_actions(repo, "P1", M1)]
    assert keys == ["start_first_session", "start_visit"]
    sections = JourneyService(repo).allowed_sections("P1", M1)
    assert "المؤشرات" not in sections and "المقاييس التخصصية" not in sections and "الخطط والجلسات" not in sections
    # الآدمن لا يبدأ الجلسة الأولى (يبدؤها المرشد الأساسي)
    with pytest.raises(PermissionDenied):
        SessionService(repo).start_first_session("P1", ADMIN)
    with pytest.raises(PermissionDenied):
        SessionService(repo).start_first_session("P1", M2)


def test_first_session_full_flow_and_requirements():
    repo = world()
    sessions = SessionService(repo); ind = IndicatorService(repo)
    sid = sessions.start_first_session("P1", M1, "حضوري")
    s = sessions.get(sid)
    assert s["Session_Status"] == "قيد التنفيذ" and s["Actual_Start_At"]
    assert read_meta(s)["Session_Type"] == "الجلسة الأولى"
    # لا يمكن الإنهاء قبل الموافقة والقبلي والملخص
    with pytest.raises(ValidationError) as e:
        sessions.complete(sid, M1)
    assert "موافقة المريض" in str(e.value) and "المقياس القبلي" in str(e.value) and "ملخص" in str(e.value)
    sessions.record_consent(sid, M1, True)
    aid = ind.start_assessment("P1", "قبلي", M1, session_id=sid)
    assert ind.start_assessment("P1", "قبلي", M1, session_id=sid) == aid    # لا قياس قبلي مكرر
    sessions.link_baseline(sid, aid)
    ind.save_indicator_answers(aid, "IND-01", {"IND-01-Q1": 5, "IND-01-Q2": 5})
    with pytest.raises(ValidationError):
        ind.calculate(aid)                                                  # قبلي غير مكتمل
    answer_all(ind, aid)
    result = ind.calculate(aid)
    assert result["Plan_ID"] == "PL1" and result["Rule_ID"] == "RULE-IND-01-HIGH"
    with pytest.raises(ValidationError):
        sessions.complete(sid, M1)                                          # الملخص ما زال ناقصًا
    # فتح نموذج الملخص لا يغير الحالة؛ الحفظ منفصل عن الإكمال
    sessions.save_summary(sid, M1, "تعارف وتقييم أولي")
    assert sessions.get(sid)["Session_Status"] == "قيد التنفيذ"
    assert not PatientRules(repo).patient_journey_open("P1")               # الرحلة مغلقة قبل إنهاء الجلسة
    out = sessions.complete(sid, M1)
    s = sessions.get(sid)
    assert s["Session_Status"] == "مكتملة" and s["Actual_End_At"]
    assert isinstance(out["duration_minutes"], int) and 0 <= out["duration_minutes"] < 5
    assert PatientRules(repo).patient_journey_open("P1")
    assert patient_is_eligible_for_support_session(repo, "P1")


def test_next_actions_open_after_first_session():
    repo = world()
    do_first_session(repo)
    keys = [a.key for a in get_patient_next_actions(repo, "P1", M1)]
    assert "assign_plan" in keys and "start_first_session" not in keys
    assert "specialized_scale" in keys and "professional" in keys
    assert JourneyService(repo).stage("P1") == "جاهز لاختيار الخطة"
    # الآن يسمح بالمقياس التخصصي
    rid = SpecializedScaleService(repo).request("P1", M1, "SPA-05", consent_checked=True)
    SpecializedScaleService(repo).save_answer(rid, "S5-1", 3)
    SpecializedScaleService(repo).save_answer(rid, "S5-2", 1)              # بند عكسي من الشيت ⇒ 3
    res = SpecializedScaleService(repo).calculate(rid)
    assert res["Score"] == 1.0 and "6 من 6" in res["Subscale_Summary"]     # 3 + (عكس 1 ⇒ 3)
    # لا يُسمح بقبلي ثانٍ
    with pytest.raises(ValidationError):
        IndicatorService(repo).start_assessment("P1", "قبلي", M1)


# ---------------------------------------------------------------------------
# 2) الخطة والجلسات والمقياس البعدي والإغلاق
# ---------------------------------------------------------------------------
def test_assign_plan_creates_first_unbooked_in_person_session_and_post_gate():
    repo = world()
    do_first_session(repo)
    aid, sid = assign_pl1(repo)
    s = SessionService(repo).get(sid)
    assert s["Session_Status"] == "غير محجوزة" and s["Delivery_Mode"] == "حضوري" and not s["Slot_ID"]
    assert s["Plan_Session_ID"] == "PL1-S01"
    # المقياس البعدي ممنوع قبل إكمال جلسات الخطة — في طبقة الخدمة
    with pytest.raises(ValidationError):
        IndicatorService(repo).start_assessment("P1", "بعدي", M1)
    # لا تُسند الخطة نفسها مرتين
    with pytest.raises(ValidationError):
        PlanService(repo).assign_plan("P1", "PL1", M1)


def test_full_plan_cycle_post_assessment_close_and_followup():
    repo = world()
    do_first_session(repo)
    aid, sid1 = assign_pl1(repo)
    sessions = SessionService(repo)
    # حضوري غير محجوزة: يمكن البدء مباشرة
    assert "start" in sessions.actions_for(sessions.get(sid1), M1)
    out = run_session(repo, sid1, followup_days=5)
    sid2 = out["next_session_id"]
    s2 = sessions.get(sid2)
    assert s2["Plan_Session_ID"] == "PL1-S02" and s2["Mentor_ID"] == "M1"
    assert s2["Session_Status"] == "بانتظار تأكيد المرشد" and s2["Slot_ID"]  # مجدولة تلقائيًا من توافر المرشد
    with pytest.raises(ValidationError):
        IndicatorService(repo).start_assessment("P1", "بعدي", M1)          # ما زالت جلسة ناقصة
    sessions.mentor_confirm(sid2, M1)
    assert sessions.get(sid2)["Session_Status"] == "بانتظار موافقة المريض"
    sessions.patient_confirm(sid2, ADMIN)
    assert sessions.get(sid2)["Session_Status"] == "مؤكد"
    last = run_session(repo, sid2)
    assert last["next_session_id"] == ""
    assert JourneyService(repo).stage("P1") == "بانتظار المقياس البعدي"
    ind = IndicatorService(repo)
    post = ind.start_assessment("P1", "بعدي", M1)
    answer_all(ind, post, {"IND-01": 2, "IND-02": 1, "IND-03": 5, "IND-04": 5})
    ind.calculate(post)
    plans = PlanService(repo)
    assert plans.close_options(repo.get("إسناد الخطط", aid))["close"]
    plans.close_plan(aid, M1)
    a = repo.get("إسناد الخطط", aid)
    assert a["Status"] == "مكتملة" and "اكتمال" in a["سبب الاكتمال"]
    plans.start_followup(aid, M1)
    assert repo.get("إسناد الخطط", aid)["Followup_Status"] == "نشطة"


def test_early_close_unlocks_post_assessment():
    repo = world()
    do_first_session(repo)
    aid, sid1 = assign_pl1(repo)
    plans = PlanService(repo)
    with pytest.raises(ValidationError):
        plans.close_plan(aid, M1)                                           # إغلاق عادي ممنوع
    plans.close_plan(aid, M1, early=True, reason="تحسن واضح")
    assert SessionService(repo).get(sid1)["Session_Status"] == "ملغاة"
    ok, _ = PatientRules(repo).post_assessment_allowed("P1")
    assert ok


# ---------------------------------------------------------------------------
# 3) الجدولة والتأكيد والمواعيد
# ---------------------------------------------------------------------------
def test_patient_and_mentor_confirm_rules_and_slot_release():
    repo = world()
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    sessions = SessionService(repo)
    slot = sessions.scheduling.available_slots("M1", "حضوري", "F1")[0]["Slot_ID"]
    sessions.schedule(sid, "حضوري", slot, M1)
    s = sessions.get(sid)
    assert s["Session_Status"] == "بانتظار موافقة المريض"
    assert repo.get("المواعيد المتاحة", slot)["Booking_Record_ID"] == sid
    # المرشد لا يؤكد عن المريض، والآدمن فقط يرى إجراءات المريض
    assert sessions.actions_for(s, ADMIN)[:2] == ["patient_confirm", "patient_unsuitable"]
    assert "start" not in sessions.actions_for(s, M1) and "patient_confirm" not in sessions.actions_for(s, M1)
    with pytest.raises(PermissionDenied):
        sessions.patient_confirm(sid, M1)
    with pytest.raises(PermissionDenied):
        sessions.mentor_confirm(sid, M1)                                    # ليست بانتظار المرشد
    # موعد غير مناسب للمريض ⇒ تحرير الموعد وإعادة الجدولة
    sessions.mark_patient_unsuitable(sid, ADMIN)
    s = sessions.get(sid)
    assert s["Session_Status"] == "موعد غير مناسب للمريض" and not s["Slot_ID"]
    assert repo.get("المواعيد المتاحة", slot)["Booking_Record_ID"] == ""
    assert "schedule" in sessions.actions_for(s, M1)


def test_slot_cannot_be_booked_twice_and_mentor_unsuitable_releases():
    repo = world(data={"Patients": [
        {"Patient_ID": "P1", "الاسم": "عبدالله", "Facility_ID": "F1", "File_Status": "نشط", "Life_Status": "حى", "Primary_Mentor_ID": "M1"},
        {"Patient_ID": "P2", "الاسم": "سعد", "Facility_ID": "F1", "File_Status": "نشط", "Life_Status": "حى", "Primary_Mentor_ID": "M1"}]})
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    sessions = SessionService(repo)
    slot = sessions.scheduling.available_slots("M1", "حضوري", "F1")[0]["Slot_ID"]
    sessions.schedule(sid, "حضوري", slot, M1)
    with pytest.raises(ValidationError):
        sessions.scheduling.book_slot(slot, "OTHER-SESSION")
    # الجلسة المجدولة تلقائيًا بانتظار المرشد ⇒ «غير مناسب للمرشد» يحرر الموعد
    sessions.patient_confirm(sid, ADMIN)
    nxt = run_session(repo, sid)["next_session_id"]
    s2 = sessions.get(nxt); slot2 = s2["Slot_ID"]
    assert repo.get("المواعيد المتاحة", slot2)["Booking_Record_ID"] == nxt
    with pytest.raises(PermissionDenied):
        sessions.mark_mentor_unsuitable(nxt, M2)
    sessions.mark_mentor_unsuitable(nxt, M1)
    assert sessions.get(nxt)["Session_Status"] == "موعد غير مناسب للمرشد"
    assert repo.get("المواعيد المتاحة", slot2)["Booking_Record_ID"] == ""


def test_start_rules_admin_cannot_start_and_status_must_allow():
    repo = world()
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    sessions = SessionService(repo)
    with pytest.raises(PermissionDenied):
        sessions.start(sid, ADMIN)
    with pytest.raises(PermissionDenied):
        sessions.start(sid, M2)
    # عن بعد غير محجوزة لا تبدأ دون موعد مؤكد
    repo.update(SESS, sid, {"Delivery_Mode": "عن بعد"})
    assert not ssm.can_start_session(sessions.get(sid), M1)
    repo.update(SESS, sid, {"Delivery_Mode": "حضوري"})
    sessions.start(sid, M1)
    s = sessions.get(sid)
    assert "start" not in sessions.actions_for(s, M1)
    assert {"summary", "complete"} <= set(sessions.actions_for(s, M1))
    with pytest.raises(ValidationError):
        sessions.complete(sid, M1)                                          # لا ملخص


# ---------------------------------------------------------------------------
# 4) الإحالة
# ---------------------------------------------------------------------------
def test_delegation_full_path_and_return_to_original():
    repo = world()
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    sessions = SessionService(repo)
    sessions.delegate(sid, "M2", M1, "سفر المرشد")
    s = sessions.get(sid)
    assert s["Mentor_ID"] == "M1" and s["Delegated_To_Mentor_ID"] == "M2"   # لا يتغير Mentor_ID
    assert s["Session_Status"] == "محالة - بانتظار تحديد الموعد"
    # تظهر للمحال إليه، والمرشد الأصلي لا يحدد الموعد
    assert sid in {r["Support_Session_Record_ID"] for r in sessions.delegated_sessions(M2)}
    assert "schedule_delegated" in sessions.actions_for(s, M2)
    assert "schedule_delegated" not in sessions.actions_for(s, M1) and "schedule" not in sessions.actions_for(s, M1)
    m1_slot = sessions.scheduling.available_slots("M1", "حضوري", "F1")[0]["Slot_ID"]
    with pytest.raises(PermissionDenied):
        sessions.schedule(sid, "حضوري", m1_slot, M1)
    with pytest.raises(ValidationError):
        sessions.schedule(sid, "حضوري", m1_slot, M2)                       # يجب أن يكون من توافر المحال إليه
    slot = book_and_confirm(repo, sid, M2)
    assert slot.startswith("M2-")
    s = sessions.get(sid)
    # المرشد الأصلي لا يبدأ الجلسة المحالة
    with pytest.raises(PermissionDenied):
        sessions.start(sid, M1)
    out = run_session(repo, sid, M2, followup_days=5)
    s = sessions.get(sid)
    assert s["Session_Status"] == "مكتملة" and s["Delegation_Status"] == "منتهية"
    nxt = sessions.get(out["next_session_id"])
    assert nxt["Mentor_ID"] == "M1" and not nxt["Delegated_To_Mentor_ID"]  # الجلسة التالية تعود للأصلي


# ---------------------------------------------------------------------------
# 5) النقل
# ---------------------------------------------------------------------------
def test_transfer_reject_keeps_mentor_then_accept_moves():
    repo = world()
    do_first_session(repo)
    ms = MentorService(repo)
    req = ms.request_transfer("P1", "M2", M1, "قرب السكن")
    r = repo.get("إسناد المرشد", req)
    assert r["Status"] == "قيد الانتظار" and r["Is_Primary"] is False
    assert repo.get("Patients", "P1")["Primary_Mentor_ID"] == "M1"        # يبقى القديم قبل القبول
    with pytest.raises(ValidationError):
        ms.request_transfer("P1", "M3", M1)                                 # طلب معلق قائم
    with pytest.raises(PermissionDenied):
        ms.reject_transfer(req, M3)                                         # ليس موجهًا له
    ms.reject_transfer(req, M2, "لا سعة حاليًا")
    r = repo.get("إسناد المرشد", req)
    assert r["Status"] == "مرفوض" and r["Ended_At"]
    assert repo.get("Patients", "P1")["Primary_Mentor_ID"] == "M1"
    assert any(a["Action"] == "رفض نقل مريض" and "لا سعة" in a["Details"] for a in repo.rows(AUDIT_SHEET))
    req2 = ms.request_transfer("P1", "M2", M1)
    ms.accept_transfer(req2, M2)
    p = repo.get("Patients", "P1")
    assert p["Primary_Mentor_ID"] == "M2" and p["Primary_Mentor_Assignment_ID"] == req2 and p["Mentor_Assigned_At"]
    assert repo.get("إسناد المرشد", "MA1")["Status"] == "منتهي"
    assert repo.get("إسناد المرشد", req2)["Is_Primary"] is True and repo.get("إسناد المرشد", req2)["Status"] == "نشط"


def test_transfer_rejection_uses_migration_columns_when_present():
    repo = world(extra_columns={"إسناد المرشد": ["Rejected_At", "Rejected_By", "Rejection_Reason"]})
    do_first_session(repo)
    ms = MentorService(repo)
    req = ms.request_transfer("P1", "M2", M1)
    ms.reject_transfer(req, ADMIN, "سبب")
    r = repo.get("إسناد المرشد", req)
    assert r["Rejected_By"] == "admin@test.sa" and r["Rejection_Reason"] == "سبب" and r["Rejected_At"]


# ---------------------------------------------------------------------------
# 6) المدة ومنع التكرار
# ---------------------------------------------------------------------------
def test_duration_minutes_is_real_minutes():
    assert compute_duration_minutes("12/12/2026 10:00:00", datetime(2026, 12, 12, 10, 45, 10)) == 45
    assert compute_duration_minutes("10:00:00", datetime(2026, 12, 12, 10, 30, 0), "12/12/2026") == 30
    assert compute_duration_minutes("23:50:00", datetime(2026, 12, 13, 0, 20, 0), "12/12/2026") == 30
    assert compute_duration_minutes("", datetime.now()) is None
    assert compute_duration_minutes("12/12/2026 11:00:00", datetime(2026, 12, 12, 10, 0)) is None


def test_next_session_never_created_twice():
    repo = world()
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    sessions = SessionService(repo)
    out = run_session(repo, sid, followup_days=5)
    assert out["next_session_id"]
    done = sessions.get(sid)
    again = sessions._create_next_session(done, {"Session_ID": "PL1-S02"}, date.today(), "حضوري", M1)
    assert again == ""
    repo.update(SESS, sid, {"Next_Session_Created": False})
    assert sessions._create_next_session(sessions.get(sid), {"Session_ID": "PL1-S02"}, date.today(), "حضوري", M1) == ""
    assert len([r for r in repo.rows(SESS) if r["Plan_Session_ID"] == "PL1-S02"]) == 1


# ---------------------------------------------------------------------------
# 7) حالة المريض
# ---------------------------------------------------------------------------
def test_patient_status_validator_rules():
    cur = {"الاسم": "عبدالله", "File_Status": "نشط", "Life_Status": "حى", "Closure_Reason": "", "Death_Date": ""}
    with pytest.raises(ValidationError, match="سبب الإغلاق"):
        validate_patient_status_update(cur, {"File_Status": "مغلق", "Life_Status": "حى"})
    with pytest.raises(ValidationError, match="تاريخ الوفاة"):
        validate_patient_status_update(cur, {"File_Status": "مغلق", "Closure_Reason": "وفاة", "Life_Status": "متوفى"})
    with pytest.raises(ValidationError, match="المستقبل"):
        validate_patient_status_update(cur, {"File_Status": "مغلق", "Closure_Reason": "وفاة", "Life_Status": "متوفى",
                                             "Death_Date": date.today() + timedelta(days=1)})
    with pytest.raises(ValidationError, match="مغلقًا"):
        validate_patient_status_update(cur, {"File_Status": "نشط", "Life_Status": "متوفى", "Death_Date": date.today()})
    ok = validate_patient_status_update(cur, {"File_Status": "نشط", "Life_Status": "حى", "Closure_Reason": "قديم"})
    assert ok["Closure_Reason"] == ""                                       # لا سبب إغلاق لملف نشط
    closed = {**cur, "File_Status": "مغلق", "Closure_Reason": "انتقل لمدينة أخرى"}
    with pytest.raises(ValidationError, match="إعادة فتح"):
        validate_patient_status_update(closed, {"File_Status": "نشط", "Life_Status": "حى"})
    assert validate_patient_status_update(closed, {"File_Status": "نشط", "Life_Status": "حى"}, confirm_reopen=True)["Closure_Reason"] == ""


def test_patient_status_update_permissions_audit_and_effect():
    repo = world()
    do_first_session(repo)
    ps = PatientService(repo)
    with pytest.raises(PermissionDenied):
        ps.update_status("P1", M2, {"File_Status": "مغلق", "Closure_Reason": "x", "Life_Status": "حى"})
    diff = ps.update_status("P1", M1, {"الاسم": "عبدالله محمد", "File_Status": "مغلق", "Closure_Reason": "وفاة المريض",
                                       "Life_Status": "متوفى", "Death_Date": date.today()})
    p = repo.get("Patients", "P1")
    assert p["Life_Status"] == "متوفى" and p["Death_Recorded_By"] == "M1" and p["Death_Date"]
    assert "File_Status" in diff
    audit = [a for a in repo.rows(AUDIT_SHEET) if a["Action"] == "تحديث حالة المريض"]
    assert audit and "نشط / حى" in audit[-1]["Old_Status"]
    # لا جلسات ولا تقييمات جديدة لمريض متوفى/ملف مغلق
    with pytest.raises(ValidationError):
        PlanService(repo).assign_plan("P1", "PL1", M1)
    with pytest.raises(ValidationError):
        SpecializedScaleService(repo).request("P1", M1, "SPA-05", consent_checked=True)
    with pytest.raises(ValidationError):
        ps.add_visit("P1", M1, "", "", "")
    keys = [a.key for a in get_patient_next_actions(repo, "P1", M1)]
    assert keys == ["update_status"]


# ---------------------------------------------------------------------------
# 8) التدقيق والترحيل والمؤشرات من الشيت
# ---------------------------------------------------------------------------
def test_audit_records_key_actions():
    repo = world()
    do_first_session(repo)
    _, sid = assign_pl1(repo)
    book_and_confirm(repo, sid)
    run_session(repo, sid, followup_days=5)
    actions = [a["Action"] for a in repo.rows(AUDIT_SHEET)]
    for expected in ["بدء الجلسة الأولى", "إكمال الجلسة", "إسناد خطة", "حجز موعد جلسة", "تأكيد المريض للموعد", "بدء الجلسة"]:
        assert expected in actions, expected
    start = next(a for a in repo.rows(AUDIT_SHEET) if a["Action"] == "بدء الجلسة")
    assert start["Old_Status"] == "مؤكد" and start["New_Status"] == "قيد التنفيذ" and start["Performed_By"]


def test_session_meta_falls_back_to_notes_then_uses_columns():
    repo = world()
    sid, _ = do_first_session(repo)
    s = repo.get(SESS, sid)
    assert "[[Session_Type=الجلسة الأولى]]" in s["Notes"]
    repo2 = world(extra_columns={SESS: ["Session_Type", "Patient_Consent", "Patient_Consent_At", "Baseline_Assessment_ID"]})
    sid2, aid2 = do_first_session(repo2)
    s2 = repo2.get(SESS, sid2)
    assert s2["Session_Type"] == "الجلسة الأولى" and s2["Baseline_Assessment_ID"] == aid2 and s2["Patient_Consent"] == "نعم"


def test_audit_never_blocks_when_sheet_missing():
    repo = world(missing_sheets={AUDIT_SHEET})
    do_first_session(repo)                                                  # لا استثناء
    assert PatientRules(repo).patient_journey_open("P1")


def test_indicator_thresholds_and_reverse_items_come_from_sheet():
    repo = world()
    # تغيير نطاق الاحتياج في «قواعد الربط» يغير التصنيف دون تعديل الكود
    rules = repo.data["قواعد الربط"]
    rules[0]["Min_Score"] = 4.6
    for q in repo.data["أسئلة المؤشرات"]:
        if q["Question_Code"] == "IND-03-Q2":
            q["التصحيح أو اتجاه القراءة"] = "عكسي"
    sessions = SessionService(repo); ind = IndicatorService(repo)
    sid = sessions.start_first_session("P1", M1)
    aid = ind.start_assessment("P1", "قبلي", M1, session_id=sid)
    # IND-01 = 4 (ليس احتياجًا الآن لأن الحد 4.6)، IND-03: 5 و1 عكسي(⇒5) = 5 مستقر
    ind.save_indicator_answers(aid, "IND-01", {"IND-01-Q1": 4, "IND-01-Q2": 4})
    ind.save_indicator_answers(aid, "IND-02", {"IND-02-Q1": 1, "IND-02-Q2": 1})
    ind.save_indicator_answers(aid, "IND-03", {"IND-03-Q1": 5, "IND-03-Q2": 1})
    ind.save_indicator_answers(aid, "IND-04", {"IND-04-Q1": 5, "IND-04-Q2": 5})
    res = ind.calculate(aid)
    assert res["IND-03"] == 5.0 and res["Status IND-01"] != "احتياج واضح"
    assert res["Plan_ID"] == "PL6" and res["Rule_ID"] == "RULE-NO-NEED"
    with pytest.raises(ValidationError):
        ind.save_answer(aid, "IND-01", "IND-01-Q1", 5)                       # مقفل بعد الحساب


def test_dual_need_suggests_both_single_plans_and_plm():
    repo = world()
    sessions = SessionService(repo); ind = IndicatorService(repo)
    sid = sessions.start_first_session("P1", M1)
    aid = ind.start_assessment("P1", "قبلي", M1, session_id=sid)
    answer_all(ind, aid, {"IND-01": 5, "IND-02": 5, "IND-03": 5, "IND-04": 5})
    assert ind.calculate(aid)["Plan_ID"] == "PLM"
    assert {r["Plan_ID"] for r in repo.rows("الخطط المقترحه")} == {"PL1", "PL2", "PLM"}


def test_legacy_patient_with_baseline_but_no_first_session_is_open():
    repo = world(data={"سجل الإجابات": [{"Assessment_ID": "OLD", "Patient_ID": "P1", "Stage": "ابتدائي"}],
                       "نتائج المؤشرات": [{"Assessment_ID": "OLD", "Plan_ID": "PL1"}]})
    assert PatientRules(repo).patient_journey_open("P1")


def test_data_integrity_report_flags_without_modifying():
    from services.data_integrity_service import data_integrity_report
    repo = world(data={"سجل جلسات الدعم": [
        {"Support_Session_Record_ID": "X1", "Patient_ID": "P1", "Mentor_ID": "GHOST", "Duration_Minutes": "66749766"},
        {"Support_Session_Record_ID": "X1", "Patient_ID": "", "Mentor_ID": "M1"}]})
    before = [dict(r) for r in repo.rows(SESS)]
    report = data_integrity_report(repo)
    text = " ".join(i["المشكلة"] for i in report)
    assert "مكرر" in text and "مدة غير صالحة" in text and "جلسة بدون مريض" in text and "GHOST" in text
    assert [dict(r) for r in repo.rows(SESS)] == before


def test_every_schema_column_and_migration_column_has_arabic_label():
    import json, re
    from pathlib import Path
    from database.migrations import AUDIT_HEADERS, MIGRATION_001
    from ui.labels import col, sheet
    schema = json.loads((Path(__file__).resolve().parents[1] / "data" / "schema_snapshot.json").read_text())
    cols = {h for spec in schema.values() for h in spec["headers"]} | set(AUDIT_HEADERS)
    cols |= {c for v in MIGRATION_001["add_columns"].values() for c, _ in v}
    for h in cols:
        assert not re.search(r"[A-Za-z]{3,}", col(h)), h
    for name in schema:
        assert not re.search(r"[A-Za-z]{3,}", sheet(name).replace("PL5", "")), name


def test_unique_url_paths_in_navigation():
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "streamlit_app.py").read_text(encoding="utf-8")
    paths = re.findall(r'url_path="([^"]+)"', src)
    assert len(paths) == len(set(paths)) and "render" not in paths
