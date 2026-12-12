"""رحلة المريض: تحديد الخطوة التالية المسموحة مركزيًا.

get_patient_next_actions هي المصدر الوحيد للأزرار في صفحة المريض.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import SESSION_COMPLETED, SESSION_IN_PROGRESS
from services.patient_rules import PatientRules
from services.permission_service import (
    can_manage_patient, can_request_transfer, can_update_patient_status, is_primary_mentor,
)
from services import session_state_service as ssm


@dataclass
class NextAction:
    key: str
    label: str
    hint: str = ""
    primary: bool = False
    target: dict[str, Any] = field(default_factory=dict)   # سجل يُفتح (entity, id) أو قسم في ملف المريض
    info_only: bool = False                                  # معلومة للمستخدم وليست إجراءً قابلًا للتنفيذ


STAGE_NEW = "مريض جديد"
STAGE_FIRST_SESSION = "الجلسة الأولى قيد التنفيذ"
STAGE_READY_FOR_PLAN = "جاهز لاختيار الخطة"
STAGE_IN_PLAN = "ضمن خطة علاجية"
STAGE_POST = "بانتظار المقياس البعدي"
STAGE_CLOSING = "جاهز لإغلاق الخطة"
STAGE_FOLLOWUP = "المتابعة"
STAGE_INACTIVE = "ملف غير نشط"


class JourneyService:
    def __init__(self, repo):
        self.repo = repo
        self.rules = PatientRules(repo)

    def stage(self, patient_id: str) -> str:
        p = self.rules.patient(patient_id)
        if not self.rules.patient_is_active(p):
            return STAGE_INACTIVE
        if self.rules.first_session_in_progress(patient_id):
            return STAGE_FIRST_SESSION
        if not self.rules.patient_journey_open(patient_id):
            return STAGE_NEW
        from services.plan_service import PlanService
        plans = PlanService(self.repo)
        for a in self.rules.active_assignments(patient_id):
            opts = plans.close_options(a)
            if opts["close"]:
                return STAGE_CLOSING
        if self.rules.assignment_awaiting_post(patient_id):
            return STAGE_POST
        if self.rules.active_assignments(patient_id):
            return STAGE_IN_PLAN
        if any(self.rules.assignment_closed(a) for a in self.rules.assignments(patient_id)):
            return STAGE_FOLLOWUP
        return STAGE_READY_FOR_PLAN

    def allowed_sections(self, patient_id: str, user) -> list[str]:
        p = self.rules.patient(patient_id)
        open_ = self.rules.patient_journey_open(patient_id)
        sections = ["نظرة عامة"]
        if self.rules.first_sessions(patient_id) or not open_:
            sections.append("الجلسة الأولى")
        if open_:
            sections += ["الخطط والجلسات", "المؤشرات", "المقاييس التخصصية", "التقييم المهني", "الوصفات الشرعية"]
        sections.append("الزيارات")
        if open_ and can_request_transfer(user, p):
            sections.append("نقل المريض")
        if can_update_patient_status(user, p):
            sections.append("تحديث الحالة")
        sections.append("سجل الإجراءات")
        return sections

    def get_patient_next_actions(self, patient_id: str, user) -> list[NextAction]:
        p = self.rules.patient(patient_id)
        if not p:
            return []
        acts: list[NextAction] = []
        manage = can_manage_patient(user, p)
        active = self.rules.patient_is_active(p)

        if not active:
            if can_update_patient_status(user, p):
                acts.append(NextAction("update_status", "تحديث حالة المريض", self.rules.inactive_reason(p),
                                       True, {"section": "تحديث الحالة"}))
            return acts

        # 1) لا مرشد أساسي
        if not str(p.get("Primary_Mentor_ID", "")).strip():
            if user.is_admin:
                acts.append(NextAction("assign_mentor", "إسناد مرشد أساسي", "لا يمكن بدء الجلسة الأولى قبل إسناد مرشد", True,
                                       {"section": "نظرة عامة"}))
            return acts

        # 2) مريض جديد: الجلسة الأولى فقط (أو زيارة)
        in_progress = self.rules.first_session_in_progress(patient_id)
        if in_progress:
            sid = str(in_progress.get("Support_Session_Record_ID"))
            if ssm.can_write_summary(in_progress, user):
                acts.append(NextAction("continue_first_session", "متابعة الجلسة الأولى",
                                       "الموافقة ← المقياس القبلي ← الملخص ← الإنهاء", True, {"section": "الجلسة الأولى"}))
            else:
                acts.append(NextAction("view_first_session", "عرض الجلسة الأولى", "قيد التنفيذ لدى المرشد الأساسي",
                                       False, {"entity": "session", "id": sid}))
            return acts
        if not self.rules.patient_journey_open(patient_id):
            if is_primary_mentor(user, p):
                acts.append(NextAction("start_first_session", "بدء الجلسة الأولى",
                                       "تُسجَّل جلسة دعم فعلية: موافقة المريض ثم المقياس القبلي ثم الملخص", True,
                                       {"section": "الجلسة الأولى"}))
                acts.append(NextAction("start_visit", "بدء زيارة", "زيارة ميدانية دون مقاييس", False, {"section": "الزيارات"}))
            elif user.is_admin:
                acts.append(NextAction("await_first_session", "بانتظار الجلسة الأولى",
                                       "يبدؤها المرشد الأساسي للمريض", False, {"section": "الجلسة الأولى"}, info_only=True))
            return acts

        # 3) بعد فتح الرحلة
        from services.plan_service import PlanService
        plans = PlanService(self.repo)
        active_assignments = self.rules.active_assignments(patient_id)

        # جلسة تنتظر إجراءً من هذا المستخدم
        from services.session_service import SessionService
        sessions = SessionService(self.repo, plans=plans)
        for s in sessions.sessions_for_patient(patient_id):
            if str(s.get("Session_Status")) in {SESSION_COMPLETED, "ملغاة"}:
                continue
            acts_s = sessions.actions_for(s, user)
            useful = [a for a in acts_s if a not in {"cancel", "delegate"}]
            if useful:
                label = ssm.ACTION_LABELS.get(useful[0], "فتح الجلسة")
                title = (self.repo.get("جلسات الخطط", s.get("Plan_Session_ID")) or {}).get("عنوان الجلسة") or "الجلسة الحالية"
                acts.append(NextAction("open_session", f"{label}: {title}", str(s.get("Session_Status")), True,
                                       {"entity": "session", "id": str(s.get("Support_Session_Record_ID"))}))

        awaiting_post = self.rules.assignment_awaiting_post(patient_id)
        if awaiting_post and manage:
            acts.append(NextAction("post_assessment", "إجراء المقياس البعدي", "اكتملت جلسات الخطة", True,
                                   {"section": "المؤشرات"}))
        for a in active_assignments:
            opts = plans.close_options(a)
            if opts["close"] and manage:
                acts.append(NextAction("close_plan", "إغلاق الخطة", "اكتملت الجلسات والمقياس البعدي", True,
                                       {"entity": "plan_assignment", "id": str(a.get("Assignment_ID"))}))
        if not active_assignments and manage:
            suggested = plans.suggested_plans(patient_id)
            names = {str(p.get("Plan_ID")): str(p.get("اسم الخطة") or p.get("Plan_ID")) for p in self.repo.rows("الخطط المعتمدة")}
            hint = "الخطة المقترحة: " + "، ".join(names.get(str(s.get("Plan_ID")), str(s.get("Plan_ID"))) for s in suggested) if suggested else ""
            acts.append(NextAction("assign_plan", "اختيار وإسناد خطة", hint, not awaiting_post, {"section": "الخطط والجلسات"}))
        for a in self.rules.assignments(patient_id):
            if self.rules.assignment_closed(a) and not str(a.get("Followup_Status", "")).strip() and manage:
                acts.append(NextAction("start_followup", "بدء المتابعة بعد الخطة", "", False,
                                       {"entity": "plan_assignment", "id": str(a.get("Assignment_ID"))}))
        if manage:
            acts.append(NextAction("specialized_scale", "مقياس تخصصي", "", False, {"section": "المقاييس التخصصية"}))
            acts.append(NextAction("professional", "تقييم مهني", "", False, {"section": "التقييم المهني"}))
        return acts


def get_patient_next_actions(repo, patient_id: str, user) -> list[NextAction]:
    return JourneyService(repo).get_patient_next_actions(patient_id, user)
