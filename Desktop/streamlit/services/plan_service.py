from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from config.settings import (
    FOLLOWUP_ACTIVE, PLAN_CLOSE_DONE_REASON, PLAN_CLOSE_EARLY_REASON, PLAN_COMPLETED, PLAN_IN_PROGRESS,
    PLAN_SESSION_TYPE, SESSION_CANCELLED, SESSION_COMPLETED, SESSION_UNBOOKED,
)
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_date, fmt_datetime, new_id, safe_int, truthy
from database.base import Repository
from services.audit_service import AuditService
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient
from services.session_meta import meta_changes

SESSIONS = "سجل جلسات الدعم"


class PlanService:
    def __init__(self, repo: Repository):
        self.repo = repo
        self.rules = PatientRules(repo)
        self.audit = AuditService(repo)

    # ------------------------------------------------------------------
    def plans(self, assignable_only: bool = False) -> list[dict[str, Any]]:
        rows = self.repo.rows("الخطط المعتمدة")
        if assignable_only:
            rows = [r for r in rows if str(r.get("قابل للإسناد", "")).strip() in {"نعم", "TRUE", "True", "1"}]
        return rows

    def assignments_for_patient(self, patient_id: str, active_only: bool = False) -> list[dict[str, Any]]:
        rows = self.rules.assignments(patient_id)
        if active_only:
            rows = [r for r in rows if not self.rules.assignment_closed(r)]
        return rows

    def plan_sessions(self, plan_id: str) -> list[dict[str, Any]]:
        return self.rules.plan_sessions(plan_id)

    def suggested_plans(self, patient_id: str) -> list[dict[str, Any]]:
        """الخطط المقترحة من آخر مقياس محسوب للمريض (قبلي أو بعدي)."""
        assessments = [str(a.get("Assessment_ID")) for a in self.repo.rows("سجل الإجابات") if str(a.get("Patient_ID")) == patient_id]
        done = {str(r.get("Assessment_ID")) for r in self.repo.rows("نتائج المؤشرات")}
        latest = next((a for a in reversed(assessments) if a in done), None)
        if not latest:
            return []
        return [r for r in self.repo.rows("الخطط المقترحه") if str(r.get("Assessment_ID")) == latest]

    # ------------------------------------------------------------------
    def assign_plan(self, patient_id: str, plan_id: str, mentor_id_or_user: Any = None, start_date: date | None = None,
                    role: str = "أساسية", user=None) -> str:
        from services.auth_service import UserContext
        if isinstance(mentor_id_or_user, UserContext):
            user = mentor_id_or_user
        if user is None:
            raise PermissionDenied("يلزم تحديد المستخدم لإسناد الخطة")
        patient = self.rules.require_journey_open(patient_id)
        if not can_manage_patient(user, patient):
            raise PermissionDenied("إسناد الخطة متاح للمرشد الأساسي أو الآدمن")
        plan = self.repo.get("الخطط المعتمدة", plan_id)
        if not plan:
            raise ValidationError("الخطة غير موجودة")
        if any(str(a.get("Plan_ID")) == plan_id for a in self.rules.active_assignments(patient_id)):
            raise ValidationError("هذه الخطة مسندة للمريض ولم تُغلق بعد")
        mentor_id = str(patient.get("Primary_Mentor_ID") or user.mentor_id)
        if not mentor_id:
            raise ValidationError("لا يوجد مرشد أساسي للمريض")
        assignment_id = new_id()
        start_date = start_date or date.today()
        gap = safe_int(plan.get("Session_Gap_Days"), 5) or 5
        sessions = self.plan_sessions(plan_id)
        if not sessions:
            raise ValidationError("لا توجد جلسات مسجلة لهذه الخطة في «جلسات الخطط»")
        estimated_days = max(gap, gap * len(sessions))
        row = {
            "Assignment_ID": assignment_id, "Patient_ID": patient_id, "Plan_ID": plan_id, "Plan_Role": role,
            "Mentor_ID": mentor_id, "Status": PLAN_IN_PROGRESS, "Start_Date": fmt_date(start_date),
            "Current_Day": fmt_date(start_date), "End_Date": fmt_date(start_date + timedelta(days=estimated_days)),
            "سبب الاكتمال": "", "Followup_Status": "", "Followup_Trigger_ID": "", "Followup_Started_At": "",
            "Followup_Started_By": "", "Mentor_Decision_ID": "",
        }
        self.repo.append("إسناد الخطط", row)
        self.audit.log("إسناد خطة", "إسناد خطة", assignment_id, user=user, patient_id=patient_id,
                       new_status=PLAN_IN_PROGRESS, details={"الخطة": plan_id, "الدور": role})
        # القرار المعتمد: عند الإسناد تُنشأ أول جلسة حضورية للخطة بدون توقيت
        self.create_unbooked_plan_session(row, str(sessions[0].get("Session_ID")), user=user,
                                          delivery_mode="حضوري", mentor_id=mentor_id)
        return assignment_id

    def create_unbooked_plan_session(self, assignment: dict[str, Any], plan_session_id: str, *, user=None,
                                     delivery_mode: str = "حضوري", mentor_id: str = "", extra: dict[str, Any] | None = None,
                                     audit: bool = True) -> str:
        pid = str(assignment.get("Patient_ID"))
        patient = self.repo.get("Patients", pid) or {}
        mentor_id = mentor_id or str(patient.get("Primary_Mentor_ID") or assignment.get("Mentor_ID") or "")
        now = fmt_datetime(datetime.now())
        sid = new_id()
        row = {h: "" for h in self.repo.columns(SESSIONS)}
        row.update({
            "Support_Session_Record_ID": sid, "Patient_ID": pid, "Delivery_Mode": delivery_mode,
            "Facility_ID": patient.get("Facility_ID", "") if delivery_mode == "حضوري" else "",
            "Mentor_ID": mentor_id, "Plan_Assignment_ID": assignment.get("Assignment_ID", ""),
            "Plan_ID": assignment.get("Plan_ID", ""), "Plan_Session_ID": plan_session_id,
            "Session_Status": SESSION_UNBOOKED, "Created_At": now, "Updated_At": now,
            "Auto_Scheduled": False, "Appointment_Confirmed": False, "Next_Session_Created": False,
            "Next_Scheduling_Status": "لم يبدأ", "Is_Delegated": False,
        })
        row.update(extra or {})
        row.update(meta_changes(self.repo, row, Session_Type=PLAN_SESSION_TYPE))
        self.repo.append(SESSIONS, row)
        if audit:
            self.audit.log("إنشاء جلسة خطة", "جلسة", sid, user=user, patient_id=pid, new_status=SESSION_UNBOOKED,
                           details={"جلسة الخطة": plan_session_id})
        return sid

    def open_session_for_assignment(self, assignment_id: str) -> dict[str, Any] | None:
        return next((r for r in self.repo.rows(SESSIONS)
                     if str(r.get("Plan_Assignment_ID")) == str(assignment_id)
                     and str(r.get("Session_Status")) not in {SESSION_COMPLETED, SESSION_CANCELLED}), None)

    def allowed_next_session(self, patient_id: str, assignment_id: str, current_record_id: str = "") -> dict[str, Any] | None:
        """جلسة الخطة التي عليها الدور، فقط إن لم توجد جلسة مفتوحة لنفس الإسناد."""
        assignment = self.repo.get("إسناد الخطط", assignment_id)
        if not assignment or self.rules.assignment_closed(assignment):
            return None
        records = [r for r in self.repo.rows(SESSIONS)
                   if str(r.get("Plan_Assignment_ID")) == assignment_id
                   and str(r.get("Support_Session_Record_ID")) != current_record_id]
        if any(str(r.get("Session_Status")) not in {SESSION_COMPLETED, SESSION_CANCELLED} for r in records):
            return None
        done = {str(r.get("Plan_Session_ID")) for r in records if str(r.get("Session_Status")) == SESSION_COMPLETED}
        return next((s for s in self.plan_sessions(str(assignment.get("Plan_ID"))) if str(s.get("Session_ID")) not in done), None)

    def next_after(self, plan_id: str, plan_session_id: str) -> dict[str, Any] | None:
        sessions = self.plan_sessions(plan_id)
        current = next((s for s in sessions if str(s.get("Session_ID")) == plan_session_id), None)
        if not current:
            return None
        target_no = (safe_int(current.get("Session_No"), 0) or 0) + 1
        return next((s for s in sessions if safe_int(s.get("Session_No"), -1) == target_no), None)

    # ------------------------------------------------------------------
    # الإغلاق والمتابعة
    # ------------------------------------------------------------------
    def close_options(self, assignment: dict[str, Any]) -> dict[str, bool]:
        pid = str(assignment.get("Patient_ID"))
        if self.rules.assignment_closed(assignment):
            return {"close": False, "early": False}
        complete = self.rules.assignment_sessions_complete(assignment)
        post_done = bool(self.rules.post_assessments_since(pid, assignment.get("Start_Date")))
        plan = self.repo.get("الخطط المعتمدة", assignment.get("Plan_ID")) or {}
        return {"close": complete and post_done,
                "early": (not complete) and truthy(plan.get("Mentor_May_Close_Early"))}

    def close_plan(self, assignment_id: str, user, *, early: bool = False, reason: str = "") -> None:
        a = self.repo.get("إسناد الخطط", assignment_id)
        if not a:
            raise ValidationError("إسناد الخطة غير موجود")
        patient = self.repo.get("Patients", a.get("Patient_ID"))
        if not can_manage_patient(user, patient):
            raise PermissionDenied("إغلاق الخطة متاح للمرشد الأساسي أو الآدمن")
        opts = self.close_options(a)
        if early and not opts["early"]:
            raise ValidationError("الإغلاق المبكر غير مسموح لهذه الخطة")
        if not early and not opts["close"]:
            raise ValidationError("لا يمكن إغلاق الخطة قبل إكمال جلساتها وإجراء المقياس البعدي")
        if early:
            for s in self.repo.rows(SESSIONS):
                if str(s.get("Plan_Assignment_ID")) == assignment_id and str(s.get("Session_Status")) not in {SESSION_COMPLETED, SESSION_CANCELLED, "قيد التنفيذ"}:
                    from services.scheduling_service import SchedulingService
                    SchedulingService(self.repo).release_slot_for_session(str(s.get("Support_Session_Record_ID")))
                    self.repo.update(SESSIONS, s.get("Support_Session_Record_ID"), {"Session_Status": SESSION_CANCELLED,
                                                                                  "Updated_At": fmt_datetime(datetime.now())})
        why = (PLAN_CLOSE_EARLY_REASON if early else PLAN_CLOSE_DONE_REASON) + (f" — {reason}" if reason else "")
        self.repo.update("إسناد الخطط", assignment_id, {"Status": PLAN_COMPLETED, "سبب الاكتمال": why,
                                                       "End_Date": fmt_date(date.today())})
        self.audit.log("إغلاق الخطة", "إسناد خطة", assignment_id, user=user, patient_id=a.get("Patient_ID"),
                       old_status=a.get("Status"), new_status=PLAN_COMPLETED, details={"السبب": why})

    def start_followup(self, assignment_id: str, user) -> None:
        a = self.repo.get("إسناد الخطط", assignment_id)
        if not a:
            raise ValidationError("إسناد الخطة غير موجود")
        patient = self.repo.get("Patients", a.get("Patient_ID"))
        if not can_manage_patient(user, patient):
            raise PermissionDenied("بدء المتابعة متاح للمرشد الأساسي أو الآدمن")
        self.rules.require_active(str(a.get("Patient_ID")))
        if not self.rules.assignment_closed(a):
            raise ValidationError("تبدأ المتابعة بعد إغلاق الخطة")
        if str(a.get("Followup_Status", "")).strip():
            raise ValidationError("المتابعة مسجلة لهذه الخطة بالفعل")
        self.repo.update("إسناد الخطط", assignment_id, {
            "Followup_Status": FOLLOWUP_ACTIVE, "Followup_Started_At": fmt_datetime(datetime.now()),
            "Followup_Started_By": user.mentor_id or user.email})
        self.audit.log("بدء المتابعة", "إسناد خطة", assignment_id, user=user, patient_id=a.get("Patient_ID"),
                       new_status=FOLLOWUP_ACTIVE)
