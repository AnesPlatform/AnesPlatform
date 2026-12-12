"""قواعد رحلة المريض المركزية.

كل الخدمات تستدعي هذه الدوال قبل أي إجراء علاجي، فالمنع يتم في طبقة الخدمات
وليس بإخفاء الأزرار فقط. الواجهة تستخدم الدوال نفسها لتحديد ما يظهر.
"""
from __future__ import annotations

from typing import Any

from config.settings import (
    BASELINE_STAGES, FILE_CLOSED, LIFE_DECEASED, PLAN_CLOSED_STATUSES, POST_STAGES,
    SESSION_CANCELLED, SESSION_COMPLETED, SESSION_IN_PROGRESS,
)
from core.errors import ValidationError
from core.utils import parse_date, parse_datetime
from services.session_meta import is_first_session, read_meta

SESSIONS = "سجل جلسات الدعم"


class PatientRules:
    def __init__(self, repo):
        self.repo = repo

    # ------------------------------------------------------------------
    # حالة المريض
    # ------------------------------------------------------------------
    def patient(self, patient_id: str) -> dict[str, Any] | None:
        return self.repo.get("Patients", patient_id)

    @staticmethod
    def patient_is_active(patient: dict[str, Any] | None) -> bool:
        if not patient:
            return False
        if str(patient.get("File_Status", "")).strip() == FILE_CLOSED:
            return False
        if str(patient.get("Life_Status", "")).strip() == LIFE_DECEASED:
            return False
        return True

    @staticmethod
    def inactive_reason(patient: dict[str, Any] | None) -> str:
        if not patient:
            return "المريض غير موجود"
        if str(patient.get("Life_Status", "")).strip() == LIFE_DECEASED:
            return "المريض متوفى؛ لا تُنشأ جلسات أو تقييمات علاجية جديدة"
        if str(patient.get("File_Status", "")).strip() == FILE_CLOSED:
            return "ملف المريض مغلق؛ يلزم إعادة فتح الملف أولًا"
        return ""

    def require_active(self, patient_id: str) -> dict[str, Any]:
        p = self.patient(patient_id)
        if not self.patient_is_active(p):
            raise ValidationError(self.inactive_reason(p))
        return p  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # المقياس القبلي والجلسة الأولى
    # ------------------------------------------------------------------
    def _assessments(self, patient_id: str, stages: set[str]) -> list[dict[str, Any]]:
        return [a for a in self.repo.rows("سجل الإجابات")
                if str(a.get("Patient_ID")) == patient_id and str(a.get("Stage", "")).strip() in stages]

    def _calculated_ids(self) -> set[str]:
        return {str(r.get("Assessment_ID")) for r in self.repo.rows("نتائج المؤشرات")}

    def completed_baselines(self, patient_id: str) -> list[dict[str, Any]]:
        done = self._calculated_ids()
        return [a for a in self._assessments(patient_id, BASELINE_STAGES) if str(a.get("Assessment_ID")) in done]

    def patient_has_completed_baseline(self, patient_id: str) -> bool:
        return bool(self.completed_baselines(patient_id))

    def open_baseline(self, patient_id: str) -> dict[str, Any] | None:
        done = self._calculated_ids()
        rows = [a for a in self._assessments(patient_id, BASELINE_STAGES) if str(a.get("Assessment_ID")) not in done]
        return rows[-1] if rows else None

    def first_sessions(self, patient_id: str) -> list[dict[str, Any]]:
        return [s for s in self.repo.rows(SESSIONS)
                if str(s.get("Patient_ID")) == patient_id and is_first_session(s)
                and str(s.get("Session_Status")) != SESSION_CANCELLED]

    def first_session(self, patient_id: str) -> dict[str, Any] | None:
        rows = self.first_sessions(patient_id)
        return rows[-1] if rows else None

    def first_session_completed(self, patient_id: str) -> bool:
        return any(str(s.get("Session_Status")) == SESSION_COMPLETED for s in self.first_sessions(patient_id))

    def first_session_in_progress(self, patient_id: str) -> dict[str, Any] | None:
        return next((s for s in self.first_sessions(patient_id) if str(s.get("Session_Status")) == SESSION_IN_PROGRESS), None)

    def patient_journey_open(self, patient_id: str) -> bool:
        """تُفتح بقية الرحلة بعد اكتمال المقياس القبلي وإنهاء الجلسة الأولى.

        المرضى التاريخيون الذين لديهم مقياس قبلي محسوب دون سجل «جلسة أولى»
        (قبل اعتماد هذا المسار) تُفتح رحلتهم، لأن القبلي هو جوهر الشرط.
        """
        if not self.patient_has_completed_baseline(patient_id):
            return False
        firsts = self.first_sessions(patient_id)
        if not firsts:
            return True
        return any(str(s.get("Session_Status")) == SESSION_COMPLETED for s in firsts)

    def require_journey_open(self, patient_id: str) -> dict[str, Any]:
        p = self.require_active(patient_id)
        if not self.patient_has_completed_baseline(patient_id):
            raise ValidationError("لا يمكن تنفيذ هذا الإجراء قبل إكمال المقياس القبلي داخل الجلسة الأولى")
        if not self.patient_journey_open(patient_id):
            raise ValidationError("يجب إنهاء الجلسة الأولى أولًا")
        return p

    def patient_is_eligible_for_support_session(self, patient_id: str) -> bool:
        return self.patient_is_active(self.patient(patient_id)) and self.patient_journey_open(patient_id)

    def baseline_id_for_session(self, session: dict[str, Any]) -> str:
        return read_meta(session).get("Baseline_Assessment_ID", "")

    # ------------------------------------------------------------------
    # الخطط والمقياس البعدي
    # ------------------------------------------------------------------
    def plan_sessions(self, plan_id: str) -> list[dict[str, Any]]:
        from core.utils import safe_int
        rows = [r for r in self.repo.rows("جلسات الخطط") if str(r.get("Plan_Code")) == plan_id]
        return sorted(rows, key=lambda r: safe_int(r.get("Session_No"), 999) or 999)

    def assignment_progress(self, assignment: dict[str, Any]) -> tuple[int, int]:
        """(عدد جلسات الخطة المكتملة، العدد المطلوب)."""
        required = {str(s.get("Session_ID")) for s in self.plan_sessions(str(assignment.get("Plan_ID")))}
        done = {str(s.get("Plan_Session_ID")) for s in self.repo.rows(SESSIONS)
                if str(s.get("Plan_Assignment_ID")) == str(assignment.get("Assignment_ID"))
                and str(s.get("Session_Status")) == SESSION_COMPLETED}
        return len(required & done), len(required)

    def assignment_sessions_complete(self, assignment: dict[str, Any]) -> bool:
        done, total = self.assignment_progress(assignment)
        return total > 0 and done >= total

    @staticmethod
    def assignment_closed(assignment: dict[str, Any]) -> bool:
        return str(assignment.get("Status", "")).strip() in PLAN_CLOSED_STATUSES

    def assignments(self, patient_id: str) -> list[dict[str, Any]]:
        return [a for a in self.repo.rows("إسناد الخطط") if str(a.get("Patient_ID")) == patient_id]

    def active_assignments(self, patient_id: str) -> list[dict[str, Any]]:
        return [a for a in self.assignments(patient_id) if not self.assignment_closed(a)]

    def post_assessments_since(self, patient_id: str, since: Any) -> list[dict[str, Any]]:
        done = self._calculated_ids()
        since_d = parse_date(since)
        out = []
        for a in self._assessments(patient_id, POST_STAGES):
            if str(a.get("Assessment_ID")) not in done:
                continue
            created = parse_datetime(a.get("Created_At"))
            if since_d is None or created is None or created.date() >= since_d:
                out.append(a)
        return out

    def assignment_awaiting_post(self, patient_id: str) -> dict[str, Any] | None:
        """إسناد اكتملت جلساته (أو أُغلق مبكرًا) ولم يُجرَ له مقياس بعدي بعد بدايته."""
        for a in reversed(self.assignments(patient_id)):
            eligible = self.assignment_sessions_complete(a) or (
                self.assignment_closed(a) and "مبكر" in str(a.get("سبب الاكتمال", "")))
            if eligible and not self.post_assessments_since(patient_id, a.get("Start_Date")):
                return a
        return None

    def post_assessment_allowed(self, patient_id: str) -> tuple[bool, str]:
        if not self.patient_is_active(self.patient(patient_id)):
            return False, self.inactive_reason(self.patient(patient_id))
        if not self.patient_journey_open(patient_id):
            return False, "لا يجوز المقياس البعدي قبل المقياس القبلي والجلسة الأولى"
        if not self.assignments(patient_id):
            return False, "لا توجد خطة مسندة للمريض"
        if not self.assignment_awaiting_post(patient_id):
            return False, "لا يجوز المقياس البعدي قبل إكمال جلسات الخطة المطلوبة"
        return True, ""

    def require_post_assessment_allowed(self, patient_id: str) -> None:
        ok, reason = self.post_assessment_allowed(patient_id)
        if not ok:
            raise ValidationError(reason)


# ---------------------------------------------------------------------------
# دوال بالأسماء المعتمدة في المواصفة
# ---------------------------------------------------------------------------
def patient_is_active(patient: dict[str, Any] | None) -> bool:
    return PatientRules.patient_is_active(patient)


def patient_has_completed_baseline(repo, patient_id: str) -> bool:
    return PatientRules(repo).patient_has_completed_baseline(patient_id)


def patient_is_eligible_for_support_session(repo, patient_id: str) -> bool:
    return PatientRules(repo).patient_is_eligible_for_support_session(patient_id)
