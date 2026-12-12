from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from config.settings import (
    DELEGATION_ACTIVE, DELEGATION_ENDED, FIRST_SESSION_TYPE,
    SESSION_AWAITING_MENTOR, SESSION_AWAITING_PATIENT, SESSION_CANCELLED, SESSION_COMPLETED,
    SESSION_CONFIRMED, SESSION_DELEGATED_WAITING, SESSION_IN_PROGRESS, SESSION_UNBOOKED,
    SESSION_UNSUITABLE_MENTOR, SESSION_UNSUITABLE_PATIENT,
)
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_date, fmt_datetime, new_id, parse_date, parse_datetime, parse_time, safe_int, truthy
from database.base import Repository
from services import session_state_service as ssm
from services.audit_service import AuditService
from services.auth_service import UserContext
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient, can_view_session, executing_mentor_id, is_delegated
from services.plan_service import PlanService
from services.scheduling_service import SchedulingService
from services.session_meta import is_first_session, meta_changes, read_meta

SHEET = "سجل جلسات الدعم"


def compute_duration_minutes(start: Any, end: Any, session_date: Any = None) -> int | None:
    """مدة الجلسة الفعلية بالدقائق من فرق وقت البدء والانتهاء.

    يدعم القيم التاريخية التي تحمل الوقت فقط (تُدمج مع تاريخ الجلسة)،
    ولا يحوّل الأرقام التسلسلية بطريقة تنتج قيمًا ضخمة.
    """
    end_dt = parse_datetime(end) if not isinstance(end, datetime) else end
    if end_dt is None:
        return None
    raw = str(start or "").strip()
    start_dt = None
    if raw and (":" in raw and "/" not in raw and "-" not in raw):
        t = parse_time(raw)
        base = parse_date(session_date) or end_dt.date()
        start_dt = datetime.combine(base, t) if t else None
        if start_dt and start_dt > end_dt:
            start_dt -= timedelta(days=1)
    else:
        start_dt = start if isinstance(start, datetime) else parse_datetime(start)
    if start_dt is None:
        return None
    seconds = (end_dt - start_dt).total_seconds()
    if seconds < 0:
        return None
    minutes = int(round(seconds / 60))
    return max(1, minutes) if seconds > 0 else 0


class SessionService:
    def __init__(self, repo: Repository, scheduling: SchedulingService | None = None, plans: PlanService | None = None):
        self.repo = repo
        self.scheduling = scheduling or SchedulingService(repo)
        self.plans = plans or PlanService(repo)
        self.rules = PatientRules(repo)
        self.audit = AuditService(repo)

    # ------------------------------------------------------------------
    # القراءة
    # ------------------------------------------------------------------
    def get(self, session_id: str) -> dict[str, Any]:
        s = self.repo.get(SHEET, session_id)
        if not s:
            raise ValidationError("الجلسة غير موجودة")
        return s

    def sessions_for_patient(self, patient_id: str) -> list[dict[str, Any]]:
        return [r for r in self.repo.rows(SHEET) if str(r.get("Patient_ID")) == patient_id]

    def visible_sessions(self, user: UserContext) -> list[dict[str, Any]]:
        return [r for r in self.repo.rows(SHEET) if can_view_session(user, r)]

    def delegated_sessions(self, user: UserContext, active_only: bool = True) -> list[dict[str, Any]]:
        rows = self.repo.rows(SHEET)
        if active_only:
            rows = [r for r in rows if str(r.get("Delegation_Status")) == DELEGATION_ACTIVE]
        else:
            rows = [r for r in rows if str(r.get("Delegated_To_Mentor_ID", "")).strip()]
        if user.is_admin:
            return rows
        return [r for r in rows if user.mentor_id in {str(r.get("Delegated_To_Mentor_ID")), str(r.get("Original_Mentor_ID"))}]

    def actions_for(self, session: dict[str, Any], user: UserContext) -> list[str]:
        pid = str(session.get("Patient_ID"))
        patient = self.rules.patient(pid)
        baseline_done = True
        if is_first_session(session):
            bid = read_meta(session).get("Baseline_Assessment_ID", "")
            baseline_done = bool(bid) and bid in {str(a.get("Assessment_ID")) for a in self.rules.completed_baselines(pid)}
        return ssm.available_actions(session, user,
                                     patient_active=self.rules.patient_is_active(patient),
                                     journey_open=self.rules.patient_journey_open(pid),
                                     baseline_done=baseline_done)

    # ------------------------------------------------------------------
    # الجلسة الأولى
    # ------------------------------------------------------------------
    def start_first_session(self, patient_id: str, user: UserContext, delivery_mode: str = "حضوري") -> str:
        patient = self.rules.require_active(patient_id)
        if not user.mentor_id or str(patient.get("Primary_Mentor_ID", "")) != user.mentor_id:
            raise PermissionDenied("بدء الجلسة الأولى متاح للمرشد الأساسي للمريض فقط")
        if self.rules.first_session_in_progress(patient_id):
            raise ValidationError("توجد جلسة أولى قيد التنفيذ بالفعل")
        if self.rules.first_session_completed(patient_id) or self.rules.patient_has_completed_baseline(patient_id):
            raise ValidationError("الجلسة الأولى والمقياس القبلي مكتملان مسبقًا لهذا المريض")
        now = datetime.now()
        sid = new_id()
        row = self._empty_row()
        row.update({
            "Support_Session_Record_ID": sid,
            "Patient_ID": patient_id,
            "Delivery_Mode": delivery_mode,
            "Facility_ID": patient.get("Facility_ID", "") if delivery_mode == "حضوري" else "",
            "Mentor_ID": user.mentor_id,
            "Session_Date": fmt_date(now),
            "Scheduled_Start_At": now.strftime("%H:%M:%S"),
            "Actual_Start_At": fmt_datetime(now),
            "Session_Status": SESSION_IN_PROGRESS,
            "Created_At": fmt_datetime(now),
            "Updated_At": fmt_datetime(now),
            "Auto_Scheduled": False,
            "Appointment_Confirmed": True,
            "Next_Session_Created": False,
            "Next_Scheduling_Status": "لا توجد جلسة تالية",
            "Is_Delegated": False,
        })
        row.update(meta_changes(self.repo, row, Session_Type=FIRST_SESSION_TYPE))
        self.repo.append(SHEET, row)
        self.audit.log("بدء الجلسة الأولى", "جلسة", sid, user=user, patient_id=patient_id,
                       old_status="", new_status=SESSION_IN_PROGRESS)
        return sid

    def record_consent(self, session_id: str, user: UserContext, consented: bool) -> None:
        s = self.get(session_id)
        if not is_first_session(s) or not ssm.can_write_summary(s, user):
            raise PermissionDenied("تسجيل الموافقة متاح للمرشد المنفذ أثناء الجلسة الأولى فقط")
        value = "نعم" if consented else "لا"
        changes = meta_changes(self.repo, s, Patient_Consent=value, Patient_Consent_At=fmt_datetime(datetime.now()))
        changes["Updated_At"] = fmt_datetime(datetime.now())
        self.repo.update(SHEET, session_id, changes)
        self.audit.log("موافقة المريض على الخدمة", "جلسة", session_id, user=user,
                       patient_id=s.get("Patient_ID"), details={"الموافقة": value})

    def link_baseline(self, session_id: str, assessment_id: str) -> None:
        s = self.get(session_id)
        self.repo.update(SHEET, session_id, meta_changes(self.repo, s, Baseline_Assessment_ID=assessment_id))

    # ------------------------------------------------------------------
    # إنشاء جلسات الخطة والإحالة
    # ------------------------------------------------------------------
    def open_session_for_assignment(self, assignment_id: str) -> dict[str, Any] | None:
        return self.plans.open_session_for_assignment(assignment_id)

    def ensure_open_session(self, assignment_id: str, user: UserContext) -> str:
        """جلسة الخطة الحالية (غير المكتملة) أو إنشاء التالية «غير محجوزة» إن لم توجد."""
        existing = self.open_session_for_assignment(assignment_id)
        if existing:
            return str(existing.get("Support_Session_Record_ID"))
        assignment = self.repo.get("إسناد الخطط", assignment_id)
        if not assignment:
            raise ValidationError("إسناد الخطة غير موجود")
        pid = str(assignment.get("Patient_ID"))
        patient = self.rules.require_journey_open(pid)
        if not can_manage_patient(user, patient):
            raise PermissionDenied("إنشاء الجلسة متاح للمرشد الأساسي أو الآدمن")
        nxt = self.plans.allowed_next_session(pid, assignment_id)
        if not nxt:
            raise ValidationError("اكتملت جلسات هذه الخطة أو توجد جلسة مفتوحة")
        return self.plans.create_unbooked_plan_session(assignment, str(nxt.get("Session_ID")), user=user)

    def create_session(self, patient_id: str, plan_assignment_id: str, plan_session_id: str, mentor_id: str,
                       delivery_mode: str = "", slot_id: str = "", status: str = SESSION_UNBOOKED,
                       user: UserContext | None = None) -> str:
        """واجهة متوافقة مع الإصدار السابق: إنشاء جلسة الخطة التي عليها الدور ثم حجزها اختياريًا."""
        assignment = self.repo.get("إسناد الخطط", plan_assignment_id)
        if not assignment:
            raise ValidationError("إسناد الخطة غير موجود")
        self.rules.require_journey_open(patient_id)
        allowed = self.plans.allowed_next_session(patient_id, plan_assignment_id)
        if not allowed or str(allowed.get("Session_ID")) != plan_session_id:
            raise ValidationError("الجلسة المختارة ليست الجلسة التي عليها الدور")
        sid = self.plans.create_unbooked_plan_session(assignment, plan_session_id, user=user,
                                                      delivery_mode=delivery_mode or "حضوري", mentor_id=mentor_id)
        if slot_id and user is not None:
            self.schedule(sid, delivery_mode, slot_id, user)
        return sid

    def delegate(self, session_id: str, to_mentor_id: str, user: UserContext, reason: str = "") -> None:
        s = self.get(session_id)
        if not ssm.can_delegate_session(s, user):
            raise PermissionDenied("لا يمكن إحالة هذه الجلسة في حالتها الحالية")
        self.rules.require_journey_open(str(s.get("Patient_ID")))
        if str(s.get("Mentor_ID")) == to_mentor_id:
            raise ValidationError("لا يمكن إحالة الجلسة إلى نفس المرشد")
        if not self.repo.get("Mentors", to_mentor_id):
            raise ValidationError("المرشد المحال إليه غير موجود")
        self.scheduling.release_slot_for_session(session_id)
        now = fmt_datetime(datetime.now())
        old = s.get("Session_Status")
        self.repo.update(SHEET, session_id, {
            "Is_Delegated": True,
            "Original_Mentor_ID": s.get("Mentor_ID", ""),
            "Delegated_To_Mentor_ID": to_mentor_id,
            "Delegated_At": now,
            "Delegated_By": user.mentor_id or user.email,
            "Delegation_Status": DELEGATION_ACTIVE,
            "Delegation_Reason": reason,
            "Session_Status": SESSION_DELEGATED_WAITING,
            "Slot_ID": "", "Session_Date": "", "Scheduled_Start_At": "",
            "Appointment_Confirmed": False,
            "Updated_At": now,
        })
        self.audit.log("إحالة جلسة", "جلسة", session_id, user=user, patient_id=s.get("Patient_ID"),
                       old_status=old, new_status=SESSION_DELEGATED_WAITING,
                       details={"من": s.get("Mentor_ID"), "إلى": to_mentor_id, "السبب": reason})

    def delegate_session(self, patient_id: str, plan_assignment_id: str, plan_session_id: str,
                         original_mentor_id: str, delegated_to_mentor_id: str, delegated_by: Any, reason: str = "") -> str:
        """واجهة متوافقة: إحالة جلسة الخطة الحالية (تُنشأ غير محجوزة إن لم توجد)."""
        user = delegated_by if isinstance(delegated_by, UserContext) else UserContext(
            email=str(delegated_by), role="User", mentor_id=original_mentor_id)
        open_s = self.open_session_for_assignment(plan_assignment_id)
        if open_s and str(open_s.get("Plan_Session_ID")) != plan_session_id:
            raise ValidationError("لا يمكن إحالة هذه الجلسة الآن؛ اختر الجلسة التي عليها الدور")
        sid = str(open_s.get("Support_Session_Record_ID")) if open_s else self.ensure_open_session(plan_assignment_id, user)
        self.delegate(sid, delegated_to_mentor_id, user, reason)
        return sid

    # ------------------------------------------------------------------
    # الجدولة والتأكيد
    # ------------------------------------------------------------------
    def schedule(self, session_id: str, delivery_mode: str, slot_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        delegated = ssm.can_schedule_delegated_session(s, user)
        if not (delegated or ssm.can_schedule_session(s, user)):
            if is_delegated(s):
                raise PermissionDenied("تحديد موعد الجلسة المحالة متاح للمرشد المحال إليه فقط")
            raise PermissionDenied("لا يمكن تحديد موعد لهذه الجلسة في حالتها الحالية")
        pid = str(s.get("Patient_ID"))
        self.rules.require_journey_open(pid)
        patient = self.rules.patient(pid) or {}
        provider_id = executing_mentor_id(s)
        slot = self.repo.get("المواعيد المتاحة", slot_id)
        if not slot:
            raise ValidationError("الموعد غير موجود")
        if str(slot.get("Provider_ID")) != provider_id:
            raise ValidationError("الموعد لا يخص المرشد المنفذ للجلسة")
        if str(slot.get("Delivery_Mode")) != delivery_mode:
            raise ValidationError("طريقة تقديم الموعد لا تطابق الاختيار")
        if delivery_mode == "حضوري" and str(slot.get("Facility_ID")) != str(patient.get("Facility_ID", "")):
            raise ValidationError("الموعد الحضوري ليس في منشأة المريض")
        current_booking = str(slot.get("Booking_Record_ID", "")).strip()
        if current_booking and current_booking != session_id:
            raise ValidationError("الموعد محجوز لجلسة أخرى")
        # تحرير أي موعد سابق لهذه الجلسة ثم حجز الجديد
        old_slot = str(s.get("Slot_ID", "")).strip()
        if old_slot and old_slot != slot_id:
            self.scheduling.release_slot_for_session(session_id)
        self.scheduling.book_slot(slot_id, session_id)
        old = s.get("Session_Status")
        self.repo.update(SHEET, session_id, {
            "Delivery_Mode": delivery_mode,
            "Facility_ID": patient.get("Facility_ID", "") if delivery_mode == "حضوري" else "",
            "Slot_ID": slot_id,
            "Session_Date": slot.get("Slot_Date", ""),
            "Scheduled_Start_At": slot.get("Slot_Time", ""),
            "Session_Status": SESSION_AWAITING_PATIENT,
            "Appointment_Confirmed": False,
            "Updated_At": fmt_datetime(datetime.now()),
        })
        self.audit.log("حجز موعد جلسة", "جلسة", session_id, user=user, patient_id=pid,
                       old_status=old, new_status=SESSION_AWAITING_PATIENT,
                       details={"الموعد": slot_id, "التاريخ": slot.get("Slot_Date"), "الوقت": slot.get("Slot_Time")})

    def patient_confirm(self, session_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        if not ssm.can_patient_confirm(s, user):
            raise PermissionDenied("تأكيد المريض متاح للآدمن عندما تكون الجلسة بانتظار موافقة المريض")
        self._set_status(s, SESSION_CONFIRMED, user, "تأكيد المريض للموعد", {"Appointment_Confirmed": True})

    def mentor_confirm(self, session_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        if not ssm.can_mentor_confirm(s, user):
            raise PermissionDenied("تأكيد الموعد متاح للمرشد المنفذ عندما تكون الجلسة بانتظار تأكيده")
        self._set_status(s, SESSION_AWAITING_PATIENT, user, "تأكيد المرشد للموعد")

    def mark_patient_unsuitable(self, session_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        if not ssm.can_mark_patient_unsuitable(s, user):
            raise PermissionDenied("هذا الإجراء متاح للآدمن عندما تكون الجلسة بانتظار موافقة المريض")
        self._release_and_reschedule(s, SESSION_UNSUITABLE_PATIENT, user)

    def mark_mentor_unsuitable(self, session_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        if not ssm.can_mark_mentor_unsuitable(s, user):
            raise PermissionDenied("هذا الإجراء متاح للمرشد المسؤول عن التأكيد فقط")
        self._release_and_reschedule(s, SESSION_UNSUITABLE_MENTOR, user)

    def cancel(self, session_id: str, user: UserContext, reason: str = "") -> None:
        s = self.get(session_id)
        if not ssm.can_cancel_session(s, user):
            raise PermissionDenied("لا يمكن إلغاء هذه الجلسة")
        self.scheduling.release_slot_for_session(session_id)
        extra = {"Delegation_Status": DELEGATION_ENDED} if is_delegated(s) else {}
        self._set_status(s, SESSION_CANCELLED, user, "إلغاء الجلسة", extra, details={"السبب": reason})

    def _release_and_reschedule(self, s: dict[str, Any], unsuitable_status: str, user: UserContext) -> None:
        sid = str(s.get("Support_Session_Record_ID"))
        released = self.scheduling.release_slot_for_session(sid)
        # الجلسة المحالة تعود لانتظار تحديد الموعد من المحال إليه؛ غيرها تبقى قابلة لإعادة الجدولة
        new_status = SESSION_DELEGATED_WAITING if is_delegated(s) else unsuitable_status
        self._set_status(s, new_status, user, unsuitable_status,
                         {"Slot_ID": "", "Session_Date": "", "Scheduled_Start_At": "", "Appointment_Confirmed": False},
                         details={"الموعد المحرر": s.get("Slot_ID"), "عدد المواعيد المحررة": released})

    def _set_status(self, s: dict[str, Any], status: str, user: UserContext, action: str,
                    extra: dict[str, Any] | None = None, details: Any = None) -> None:
        sid = str(s.get("Support_Session_Record_ID"))
        changes = {"Session_Status": status, "Updated_At": fmt_datetime(datetime.now())}
        changes.update(extra or {})
        self.repo.update(SHEET, sid, changes)
        self.audit.log(action, "جلسة", sid, user=user, patient_id=s.get("Patient_ID"),
                       old_status=s.get("Session_Status"), new_status=status, details=details)

    # توافق مع الإصدار السابق
    def confirm(self, session_id: str, user: UserContext | None = None) -> None:
        s = self.get(session_id)
        if user is None:
            raise PermissionDenied("يلزم تحديد المستخدم")
        if ssm.can_patient_confirm(s, user):
            self.patient_confirm(session_id, user)
        else:
            self.mentor_confirm(session_id, user)

    # ------------------------------------------------------------------
    # التنفيذ
    # ------------------------------------------------------------------
    def can_start(self, session: dict[str, Any], user: UserContext) -> bool:
        return "start" in self.actions_for(session, user)

    def start(self, session_id: str, user: UserContext) -> None:
        s = self.get(session_id)
        if not ssm.can_start_session(s, user):
            raise PermissionDenied("لا يمكنك بدء هذه الجلسة")
        pid = str(s.get("Patient_ID"))
        if is_first_session(s):
            self.rules.require_active(pid)
        else:
            self.rules.require_journey_open(pid)
        now = fmt_datetime(datetime.now())
        self._set_status(s, SESSION_IN_PROGRESS, user, "بدء الجلسة", {"Actual_Start_At": now})

    def save_summary(self, session_id: str, user: UserContext, documentation: str) -> None:
        s = self.get(session_id)
        if not ssm.can_write_summary(s, user):
            raise PermissionDenied("كتابة الملخص متاحة للمرشد المنفذ أثناء تنفيذ الجلسة فقط")
        if not str(documentation or "").strip():
            raise ValidationError("اكتب ملخص الجلسة قبل الحفظ")
        self.repo.update(SHEET, session_id, {"Session_Documentation": documentation.strip(),
                                             "Updated_At": fmt_datetime(datetime.now())})

    def complete(self, session_id: str, user: UserContext, documentation: str | None = None,
                 followup_days: int | None = None, next_delivery_mode: str = "") -> dict[str, Any]:
        s = self.get(session_id)
        if str(s.get("Session_Status")) != SESSION_IN_PROGRESS:
            raise ValidationError("لا يمكن إكمال جلسة ليست قيد التنفيذ")
        if not ssm.can_write_summary(s, user):
            raise PermissionDenied("إكمال الجلسة متاح للمرشد المنفذ فقط")
        if documentation is not None and str(documentation).strip():
            self.save_summary(session_id, user, documentation)
            s = self.get(session_id)
        pid = str(s.get("Patient_ID"))
        first = is_first_session(s)
        baseline_done = True
        if first:
            bid = read_meta(s).get("Baseline_Assessment_ID", "")
            baseline_done = bool(bid) and bid in {str(a.get("Assessment_ID")) for a in self.rules.completed_baselines(pid)}
        missing = ssm.completion_requirements(s, baseline_done)
        if missing:
            raise ValidationError("لا يمكن إنهاء الجلسة قبل: " + "، ".join(missing))

        next_plan_session = None if first else self.plans.next_after(str(s.get("Plan_ID", "")), str(s.get("Plan_Session_ID", "")))
        if next_plan_session and (followup_days is None or followup_days <= 0):
            plan = self.repo.get("الخطط المعتمدة", s.get("Plan_ID")) or {}
            followup_days = safe_int(plan.get("Session_Gap_Days"), 5) or 5
        now = datetime.now()
        duration = compute_duration_minutes(s.get("Actual_Start_At"), now, s.get("Session_Date"))
        session_date = parse_date(s.get("Session_Date")) or now.date()
        next_due = session_date + timedelta(days=followup_days or 0) if next_plan_session else None
        changes = {
            "Session_Status": SESSION_COMPLETED,
            "Actual_End_At": fmt_datetime(now),
            "Duration_Minutes": "" if duration is None else duration,
            "Followup_Days": (followup_days or "") if next_plan_session else "",
            "Next_Session_Due_Date": fmt_date(next_due) if next_due else "",
            "Next_Delivery_Mode": (next_delivery_mode or s.get("Delivery_Mode", "")) if next_plan_session else "",
            "Next_Scheduling_Status": "جاهز للجدولة" if next_plan_session else "لا توجد جلسة تالية",
            "Updated_At": fmt_datetime(now),
        }
        if is_delegated(s):
            changes["Delegation_Status"] = DELEGATION_ENDED
        self.repo.update(SHEET, session_id, changes)
        self.audit.log("إكمال الجلسة", "جلسة", session_id, user=user, patient_id=pid,
                       old_status=SESSION_IN_PROGRESS, new_status=SESSION_COMPLETED,
                       details={"المدة بالدقائق": duration})
        created_id = ""
        if next_plan_session:
            created_id = self._create_next_session(self.get(session_id), next_plan_session, next_due,
                                                   next_delivery_mode or str(s.get("Delivery_Mode") or ""), user)
        return {"session_id": session_id, "next_session_id": created_id, "duration_minutes": duration}

    def _create_next_session(self, completed: dict[str, Any], next_plan_session: dict[str, Any], due_date,
                             next_delivery_mode: str, user: UserContext) -> str:
        sid_done = str(completed.get("Support_Session_Record_ID"))
        # منع الإنشاء المزدوج: علم السجل + وجود سجل فعلي للجلسة التالية في نفس الإسناد
        if truthy(completed.get("Next_Session_Created")):
            return ""
        existing = next((r for r in self.repo.rows(SHEET)
                         if str(r.get("Plan_Assignment_ID")) == str(completed.get("Plan_Assignment_ID"))
                         and str(r.get("Plan_Session_ID")) == str(next_plan_session.get("Session_ID"))
                         and str(r.get("Session_Status")) != SESSION_CANCELLED), None)
        if existing:
            self.repo.update(SHEET, sid_done, {"Next_Session_Created": True,
                                               "Next_Scheduling_Status": "تم إنشاء الجلسة التالية"})
            return ""
        patient = self.repo.get("Patients", completed.get("Patient_ID")) or {}
        # بعد الإحالة تعود الجلسة التالية للمرشد الأساسي (الأصلي)
        mentor_id = str(patient.get("Primary_Mentor_ID") or completed.get("Original_Mentor_ID") or completed.get("Mentor_ID") or "")
        if not mentor_id:
            return ""
        mode = next_delivery_mode or "حضوري"
        start_from = datetime.combine(due_date, datetime.min.time()) if due_date else datetime.now()
        slots = self.scheduling.available_slots(mentor_id, mode, str(patient.get("Facility_ID", "")), from_dt=max(start_from, datetime.now()))
        chosen = slots[0] if slots else None
        assignment = self.repo.get("إسناد الخطط", completed.get("Plan_Assignment_ID")) or {
            "Assignment_ID": completed.get("Plan_Assignment_ID"), "Patient_ID": completed.get("Patient_ID"),
            "Plan_ID": completed.get("Plan_ID")}
        sid = self.plans.create_unbooked_plan_session(
            assignment, str(next_plan_session.get("Session_ID")), user=user, delivery_mode=mode, mentor_id=mentor_id,
            extra={"Next_Session_Due_Date": fmt_date(due_date) if due_date else "", "Auto_Scheduled": bool(chosen)},
            audit=False)
        if chosen:
            self.scheduling.book_slot(str(chosen.get("Slot_ID")), sid)
            self.repo.update(SHEET, sid, {
                "Slot_ID": chosen.get("Slot_ID"), "Session_Date": chosen.get("Slot_Date", ""),
                "Scheduled_Start_At": chosen.get("Slot_Time", ""), "Session_Status": SESSION_AWAITING_MENTOR,
            })
        self.repo.update(SHEET, sid_done, {"Next_Session_Created": True,
                                           "Next_Scheduling_Status": "تم إنشاء الجلسة التالية"})
        self.audit.log("إنشاء الجلسة التالية", "جلسة", sid, user=user, patient_id=completed.get("Patient_ID"),
                       new_status=SESSION_AWAITING_MENTOR if chosen else SESSION_UNBOOKED,
                       details={"بعد الجلسة": sid_done, "الموعد": chosen.get("Slot_ID") if chosen else ""})
        return sid

    def _empty_row(self) -> dict[str, Any]:
        return {h: "" for h in self.repo.columns(SHEET)}
