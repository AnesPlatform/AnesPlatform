"""قواعد المؤشرات من الشيت بدل تثبيتها في الكود.

المصادر:
- «قواعد الربط»: لكل مؤشر صف (Indicator_Code + Min_Score/Max_Score) يحدد نطاق «الاحتياج الواضح»
  و«الخطة 1» المقترحة؛ وصفوف عامة RULE-DUAL / RULE-MULTI / RULE-NO-NEED بخطتها.
- «تعريف المؤشرات»: «اتجاه الاحتياج» و«الخطة الأساسية» كبديل.
- «أسئلة المؤشرات»: «التصحيح أو اتجاه القراءة» لعكس البنود العكسية (6 - الإجابة).

إن غابت قيمة من الشيت يُستخدم الافتراضي الموثق في المواصفة (3.6 / 2.4 وPL1..PL6).
"""
from __future__ import annotations

import re
from typing import Any

from config.settings import INDICATOR_CODES
from core.utils import safe_float

DEFAULT_HIGH_IS_NEED = {"IND-01": True, "IND-02": True, "IND-03": False, "IND-04": False}
DEFAULT_SINGLE = {"IND-01": ("RULE-IND-01-HIGH", "PL1"), "IND-02": ("RULE-IND-02-HIGH", "PL2"),
                  "IND-03": ("RULE-IND-03-LOW", "PL3"), "IND-04": ("RULE-IND-04-LOW", "PL4")}
DEFAULT_COMBINED = {"NO_NEED": ("RULE-NO-NEED", "PL6"), "DUAL": ("RULE-DUAL", "PLM"), "MULTI": ("RULE-MULTI", "PL5")}
SCALE_MIN, SCALE_MAX = 1.0, 5.0


def _is_disabled(row: dict[str, Any]) -> bool:
    st = str(row.get("الحالة", "")).strip()
    return any(w in st for w in ("معطل", "موقوف", "ملغ", "غير مفعل", "غير معتمد"))


def _plan_code(text: Any) -> str:
    m = re.search(r"\b(PL\d+|PLM)\b", str(text or ""))
    return m.group(1) if m else ""


def is_reversed(question: dict[str, Any]) -> bool:
    t = str(question.get("التصحيح أو اتجاه القراءة", "")).strip()
    return "عكس" in t or t.lower() in {"reverse", "reversed"}


class IndicatorRules:
    def __init__(self, repo):
        self.repo = repo
        self.rules = [r for r in self._safe("قواعد الربط") if not _is_disabled(r)]
        self.defs = {str(d.get("Indicator_Code")): d for d in self._safe("تعريف المؤشرات")}

    def _safe(self, sheet: str) -> list[dict[str, Any]]:
        try:
            return self.repo.rows(sheet)
        except Exception:
            return []

    def _indicator_rule(self, code: str) -> dict[str, Any] | None:
        return next((r for r in self.rules if str(r.get("Indicator_Code", "")).strip() == code
                     and safe_float(r.get("Min_Score")) is not None and safe_float(r.get("Max_Score")) is not None), None)

    def high_is_need(self, code: str) -> bool:
        rule = self._indicator_rule(code)
        if rule:
            return safe_float(rule.get("Min_Score")) >= (SCALE_MIN + SCALE_MAX) / 2
        direction = str((self.defs.get(code) or {}).get("اتجاه الاحتياج", ""))
        if "الأعلى" in direction or "ارتفاع" in direction:
            return True
        if "الأدنى" in direction or "الأقل" in direction or "انخفاض" in direction:
            return False
        return DEFAULT_HIGH_IS_NEED.get(code, True)

    def need_range(self, code: str) -> tuple[float, float]:
        rule = self._indicator_rule(code)
        if rule:
            return float(safe_float(rule.get("Min_Score"))), float(safe_float(rule.get("Max_Score")))
        return (3.6, 5.0) if self.high_is_need(code) else (1.0, 2.4)

    def classify(self, code: str, score: float) -> str:
        lo, hi = self.need_range(code)
        if lo <= score <= hi:
            return "احتياج واضح"
        # النطاق المستقر مرآة نطاق الاحتياج على سلم 1–5
        s_lo, s_hi = SCALE_MIN + SCALE_MAX - hi, SCALE_MIN + SCALE_MAX - lo
        if s_lo <= score <= s_hi:
            return "مستقر"
        return "وسطى"

    def _combined(self, key: str) -> tuple[str, str]:
        default_rule, default_plan = DEFAULT_COMBINED[key]
        row = next((r for r in self.rules if str(r.get("Rule_ID", "")).strip() == default_rule), None)
        plan = _plan_code(row.get("الخطة 1")) if row else ""
        return default_rule, plan or default_plan

    def single_plan(self, code: str) -> tuple[str, str]:
        rule = self._indicator_rule(code)
        if rule:
            plan = _plan_code(rule.get("الخطة 1")) or _plan_code((self.defs.get(code) or {}).get("الخطة الأساسية"))
            return str(rule.get("Rule_ID") or DEFAULT_SINGLE[code][0]), plan or DEFAULT_SINGLE[code][1]
        plan = _plan_code((self.defs.get(code) or {}).get("الخطة الأساسية"))
        return DEFAULT_SINGLE.get(code, ("", ""))[0], plan or DEFAULT_SINGLE.get(code, ("", ""))[1]

    def decide(self, clear: list[str]) -> tuple[str, str]:
        if not clear:
            return self._combined("NO_NEED")
        if len(clear) == 1:
            return self.single_plan(clear[0])
        if len(clear) == 2:
            return self._combined("DUAL")
        return self._combined("MULTI")

    def codes(self) -> tuple[str, ...]:
        return INDICATOR_CODES
