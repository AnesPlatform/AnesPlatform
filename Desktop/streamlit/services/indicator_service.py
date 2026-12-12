from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from config.settings import BASELINE_STAGES, INDICATOR_CODES, POST_STAGES, STAGE_BASELINE, STAGE_POST
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_datetime, new_id, safe_float
from database.base import Repository
from ui.labels import indicator_name
from services.audit_service import AuditService
from services.indicator_rules import IndicatorRules, is_reversed
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient


class IndicatorService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def questions(self, indicator_code: str | None = None) -> list[dict[str, Any]]:
        rows = self.repo.rows("أسئلة المؤشرات")
        if indicator_code:
            rows = [r for r in rows if str(r.get("Indicator_Code")) == indicator_code]
        return sorted(rows, key=lambda r: int(float(r.get("رقم السؤال") or 999)))

    def definitions(self) -> list[dict[str, Any]]:
        """تعريف المؤشرات من الورقة، مرتبة بالرمز. إن كانت الورقة فارغة تُستخدم الرموز الأربعة."""
        rows = [r for r in self.repo.rows("تعريف المؤشرات") if str(r.get("Indicator_Code", "")).strip()]
        if not rows:
            rows = [{"Indicator_Code": c} for c in INDICATOR_CODES]
        return sorted(rows, key=lambda r: str(r.get("Indicator_Code")))

    def answers_map(self, assessment_id: str) -> dict[str, int]:
        """إجابات القياس الحالية: رمز السؤال → الإجابة."""
        out: dict[str, int] = {}
        for r in self.repo.rows("إجابات المؤشرات"):
            if str(r.get("Assessment_ID")) == assessment_id:
                v = safe_float(r.get("Response_1_5"))
                if v is not None:
                    out[str(r.get("Question_Code"))] = int(v)
        return out

    def progress(self, assessment_id: str) -> dict[str, tuple[int, int]]:
        """لكل مؤشر: (عدد الأسئلة المجابة، إجمالي الأسئلة)."""
        answered = self.answers_map(assessment_id)
        result: dict[str, tuple[int, int]] = {}
        for code in INDICATOR_CODES:
            qs = [str(q.get("Question_Code")) for q in self.questions(code)]
            result[code] = (sum(1 for q in qs if q in answered), len(qs))
        return result

    def is_complete(self, assessment_id: str) -> bool:
        prog = self.progress(assessment_id)
        return all(total > 0 and done >= total for done, total in prog.values())

    def open_assessments(self, patient_id: str) -> list[dict[str, Any]]:
        """قياسات المريض التي بدأت ولم تُحسب نتيجتها بعد (الأحدث أولًا)."""
        done = {str(r.get("Assessment_ID")) for r in self.repo.rows("نتائج المؤشرات")}
        rows = [r for r in self.repo.rows("سجل الإجابات")
                if str(r.get("Patient_ID")) == patient_id and str(r.get("Assessment_ID")) not in done]
        return list(reversed(rows))

    def save_indicator_answers(self, assessment_id: str, indicator_code: str, answers: dict[str, int]) -> None:
        """حفظ إجابات مؤشر واحد فقط؛ يجب أن تشمل كل أسئلة المؤشر."""
        required = {str(q.get("Question_Code")) for q in self.questions(indicator_code)}
        missing = required - set(answers)
        if missing:
            raise ValidationError(f"أجب عن جميع أسئلة المؤشر قبل الحفظ؛ عدد الأسئلة الناقصة: {len(missing)}")
        for qcode, val in answers.items():
            self.save_answer(assessment_id, indicator_code, qcode, int(val))

    def start_assessment(self, patient_id: str, stage: str, created_by: Any, session_id: str = "") -> str:
        """بدء قياس مؤشرات مع تطبيق البوابة المركزية.

        - القبلي: داخل جلسة أولى قيد التنفيذ فقط، ومرة واحدة (يُستكمل القياس المفتوح إن وجد).
        - البعدي: فقط بعد إكمال جلسات الخطة المطلوبة.
        """
        rules = PatientRules(self.repo)
        patient = rules.require_active(patient_id)
        user = created_by if hasattr(created_by, "is_admin") else None
        if user is not None and not can_manage_patient(user, patient):
            raise PermissionDenied("إجراء القياس متاح للمرشد الأساسي أو الآدمن")
        if stage in BASELINE_STAGES:
            if rules.patient_has_completed_baseline(patient_id):
                raise ValidationError("المقياس القبلي مكتمل مسبقًا لهذا المريض")
            first = rules.first_session_in_progress(patient_id)
            if not first or (session_id and str(first.get("Support_Session_Record_ID")) != session_id):
                raise ValidationError("المقياس القبلي يُجرى داخل الجلسة الأولى بعد بدئها")
            existing = rules.open_baseline(patient_id)
            if existing:
                return str(existing.get("Assessment_ID"))
            stage = STAGE_BASELINE
        elif stage in POST_STAGES:
            rules.require_post_assessment_allowed(patient_id)
            stage = STAGE_POST
        else:
            raise ValidationError("مرحلة القياس غير معروفة")
        assessment_id = new_id()
        by = (user.mentor_id or user.email) if user is not None else str(created_by)
        self.repo.append("سجل الإجابات", {
            "Assessment_ID": assessment_id,
            "Patient_ID": patient_id,
            "Stage": stage,
            "Created_By": by,
            "Created_At": fmt_datetime(datetime.now()),
        })
        AuditService(self.repo).log("بدء قياس المؤشرات", "قياس", assessment_id, user=user,
                                    patient_id=patient_id, new_status=stage)
        return assessment_id

    def is_calculated(self, assessment_id: str) -> bool:
        return any(str(r.get("Assessment_ID")) == assessment_id for r in self.repo.rows("نتائج المؤشرات"))

    def save_answer(self, assessment_id: str, indicator_code: str, question_code: str, response_1_5: int) -> None:
        if response_1_5 not in {1, 2, 3, 4, 5}:
            raise ValidationError("الإجابة يجب أن تكون من 1 إلى 5")
        if not self.repo.get("سجل الإجابات", assessment_id):
            raise ValidationError("القياس غير موجود")
        if self.is_calculated(assessment_id):
            raise ValidationError("تم حساب هذا القياس؛ لا يمكن تعديل إجاباته")
        # Composite-key table: update if the same assessment/question exists, otherwise append.
        existing = next((r for r in self.repo.rows("إجابات المؤشرات")
                         if str(r.get("Assessment_ID")) == assessment_id
                         and str(r.get("Question_Code")) == question_code), None)
        if existing:
            self.repo.update_row_number("إجابات المؤشرات", int(existing["__row_number"]), {
                "Indicator_Code": indicator_code,
                "Response_1_5": response_1_5,
            })
        else:
            self.repo.append("إجابات المؤشرات", {
                "Assessment_ID": assessment_id,
                "Indicator_ID": "",
                "Indicator_Code": indicator_code,
                "Question_Code": question_code,
                "Response_1_5": response_1_5,
            })

    def calculate(self, assessment_id: str) -> dict[str, Any]:
        answers = [r for r in self.repo.rows("إجابات المؤشرات") if str(r.get("Assessment_ID")) == assessment_id]
        question_rows = self.repo.rows("أسئلة المؤشرات")
        required = defaultdict(set)
        for q in question_rows:
            required[str(q.get("Indicator_Code"))].add(str(q.get("Question_Code")))
        rules = IndicatorRules(self.repo)
        qmeta = {str(q.get("Question_Code")): q for q in question_rows}
        # إجابة واحدة لكل سؤال (آخر إجابة) — تعالج التكرار التاريخي في الإجابات
        latest: dict[str, dict[str, Any]] = {}
        for a in answers:
            latest[str(a.get("Question_Code"))] = a
        grouped: dict[str, list[float]] = defaultdict(list)
        answered_questions: dict[str, set[str]] = defaultdict(set)
        for a in latest.values():
            q = qmeta.get(str(a.get("Question_Code")), {})
            # المؤشر يُشتق من السؤال عند غيابه في الإجابة (بيانات تاريخية)
            code = str(a.get("Indicator_Code") or q.get("Indicator_Code") or "")
            val = safe_float(a.get("Response_1_5"))
            if val is not None and q and is_reversed(q):
                val = 6 - val
            if code in INDICATOR_CODES and val is not None and str(a.get("Question_Code")) in required.get(code, set()):
                grouped[code].append(val)
                answered_questions[code].add(str(a.get("Question_Code")))
        missing = {
            code: sorted(required[code] - answered_questions.get(code, set()))
            for code in INDICATOR_CODES if required[code] - answered_questions.get(code, set())
        }
        if missing:
            raise ValidationError(
                "القياس غير مكتمل. عدد الأسئلة الناقصة: "
                + "، ".join(f"{len(v)} في «{indicator_name(code)}»" for code, v in missing.items())
            )
        scores = {code: round(sum(grouped[code]) / len(grouped[code]), 2) for code in INDICATOR_CODES}
        statuses = {code: rules.classify(code, scores[code]) for code in INDICATOR_CODES}
        clear = [code for code, status in statuses.items() if status == "احتياج واضح"]
        rule_id, plan_id = rules.decide(clear)
        result = {
            "Assessment_ID": assessment_id,
            **{code: scores[code] for code in INDICATOR_CODES},
            **{f"Status {code}": statuses[code] for code in INDICATOR_CODES},
            "Rule_ID": rule_id,
            "Plan_ID": plan_id,
            "Created_At": fmt_datetime(datetime.now()),
        }
        existing = self.repo.get("نتائج المؤشرات", assessment_id)
        if existing:
            self.repo.update("نتائج المؤشرات", assessment_id, result)
        else:
            self.repo.append("نتائج المؤشرات", result)
        self._sync_suggestions(assessment_id, clear, rule_id, plan_id)
        return result

    def _sync_suggestions(self, assessment_id: str, clear: list[str], rule_id: str, plan_id: str) -> None:
        # Do not silently delete historical suggestions. Add only missing current suggestions.
        existing = {(str(r.get("Assessment_ID")), str(r.get("Plan_ID"))) for r in self.repo.rows("الخطط المقترحه")}
        plans: list[str]
        if len(clear) == 2:
            rules = IndicatorRules(self.repo)
            plans = [rules.single_plan(c)[1] for c in clear] + [plan_id]
        else:
            plans = [plan_id]
        for p in plans:
            if (assessment_id, p) not in existing:
                self.repo.append("الخطط المقترحه", {
                    "Assessment_ID": assessment_id,
                    "Rule_ID": rule_id,
                    "Plan_ID": p,
                    "Created_At": fmt_datetime(datetime.now()),
                    "Start_Date": "",
                })
