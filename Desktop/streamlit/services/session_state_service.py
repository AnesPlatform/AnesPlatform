"""آلة حالات الجلسة: شروط كل انتقال في مكان واحد.

الواجهة تستدعي available_actions لتعرض الإجراءات الصالحة فقط،
وخدمة الجلسات تستدعي الدوال نفسها قبل التنفيذ (لا يكفي إخفاء الزر).

مسار الحالات المعتمد:
    غير محجوزة ──(تحديد موعد)──► بانتظار موافقة المريض ──(تأكيد المريض: Admin)──► مؤكد
    بانتظار تأكيد المرشد ──(تأكيد المرشد)──► بانتظار موافقة المريض   (الجلسة التالية المجدولة تلقائيًا)
    مؤكد ──(بدء)──► قيد التنفيذ ──(إكمال)──► مكتملة
    غير محجوزة + حضوري ──(بدء مباشر)──► قيد التنفيذ
    محالة - بانتظار تحديد الموعد ──(المحال إليه يحدد موعدًا من توافره)──► بانتظار موافقة المريض
    موعد غير مناسب للمريض/للمرشد ──(إعادة تحديد موعد)──► بانتظار موافقة المريض
"""
from __future__ import annotations

from typing import Any

from config.settings import (
    DELEGATION_ACTIVE, RESCHEDULABLE_STATUSES, SESSION_AWAITING_MENTOR, SESSION_AWAITING_PATIENT,
    SESSION_CANCELLED, SESSION_COMPLETED, SESSION_CONFIRMED, SESSION_DELEGATED_WAITING,
    SESSION_IN_PROGRESS, SESSION_UNBOOKED,
)
from services.permission_service import executing_mentor_id, is_delegated, is_executing_mentor
from services.session_meta import is_first_session, read_meta


def _status(session: dict[str, Any]) -> str:
    return str(session.get("Session_Status", "")).strip()


def _mode(session: dict[str, Any]) -> str:
    return str(session.get("Delivery_Mode", "")).strip()


# ---------------------------------------------------------------------------
# التأكيد
# ---------------------------------------------------------------------------
def can_patient_confirm(session: dict[str, Any], user) -> bool:
    return _status(session) == SESSION_AWAITING_PATIENT and user.is_admin


def can_mark_patient_unsuitable(session: dict[str, Any], user) -> bool:
    return _status(session) == SESSION_AWAITING_PATIENT and user.is_admin


def can_mentor_confirm(session: dict[str, Any], user) -> bool:
    """المرشد المسؤول عن التأكيد هو المنفذ: المحال إليه في الإحالة، وإلا صاحب الجلسة."""
    return _status(session) == SESSION_AWAITING_MENTOR and is_executing_mentor(user, session)


def can_mark_mentor_unsuitable(session: dict[str, Any], user) -> bool:
    return can_mentor_confirm(session, user)


# ---------------------------------------------------------------------------
# الجدولة والإحالة
# ---------------------------------------------------------------------------
def can_schedule_delegated_session(session: dict[str, Any], user) -> bool:
    return (str(session.get("Delegation_Status")) == DELEGATION_ACTIVE
            and _status(session) == SESSION_DELEGATED_WAITING
            and bool(user.mentor_id)
            and str(session.get("Delegated_To_Mentor_ID")) == user.mentor_id)


def can_schedule_session(session: dict[str, Any], user) -> bool:
    """جدولة جلسة غير محالة: صاحب الجلسة أو الآدمن. المرشد الأصلي لا يجدول جلسة محالة."""
    if is_first_session(session) or is_delegated(session):
        return False
    if _status(session) not in RESCHEDULABLE_STATUSES:
        return False
    return user.is_admin or (bool(user.mentor_id) and str(session.get("Mentor_ID")) == user.mentor_id)


def can_delegate_session(session: dict[str, Any], user) -> bool:
    if is_first_session(session) or is_delegated(session):
        return False
    if not str(session.get("Plan_Assignment_ID", "")).strip():
        return False
    if _status(session) not in RESCHEDULABLE_STATUSES:
        return False
    return user.is_admin or (bool(user.mentor_id) and str(session.get("Mentor_ID")) == user.mentor_id)


def can_cancel_session(session: dict[str, Any], user) -> bool:
    if is_first_session(session):
        return False
    if _status(session) in {SESSION_IN_PROGRESS, SESSION_COMPLETED, SESSION_CANCELLED}:
        return False
    return user.is_admin or (bool(user.mentor_id) and str(session.get("Mentor_ID")) == user.mentor_id)


# ---------------------------------------------------------------------------
# التنفيذ
# ---------------------------------------------------------------------------
def can_start_session(session: dict[str, Any], user) -> bool:
    """مرشد فعلي (ليس آدمن فقط)، والجلسة مؤكدة أو حضورية غير محجوزة، والمستخدم هو المنفذ."""
    if not user.mentor_id:
        return False
    status = _status(session)
    startable = status == SESSION_CONFIRMED or (status == SESSION_UNBOOKED and _mode(session) == "حضوري")
    return startable and is_executing_mentor(user, session)


def can_write_summary(session: dict[str, Any], user) -> bool:
    return _status(session) == SESSION_IN_PROGRESS and is_executing_mentor(user, session)


def first_session_requirements(session: dict[str, Any], baseline_done: bool) -> list[str]:
    """المتطلبات الناقصة لإنهاء الجلسة الأولى."""
    meta = read_meta(session)
    missing = []
    if meta.get("Patient_Consent") != "نعم":
        missing.append("موافقة المريض على تقديم الخدمة")
    if not baseline_done:
        missing.append("إكمال المقياس القبلي")
    if not str(session.get("Session_Documentation", "")).strip():
        missing.append("ملخص الجلسة")
    return missing


def completion_requirements(session: dict[str, Any], baseline_done: bool = True) -> list[str]:
    if is_first_session(session):
        return first_session_requirements(session, baseline_done)
    return [] if str(session.get("Session_Documentation", "")).strip() else ["ملخص الجلسة"]


def can_complete_session(session: dict[str, Any], user, baseline_done: bool = True) -> bool:
    return can_write_summary(session, user) and not completion_requirements(session, baseline_done)


# ---------------------------------------------------------------------------
# قائمة الإجراءات المعروضة
# ---------------------------------------------------------------------------
ACTION_LABELS = {
    "patient_confirm": "تأكيد المريض للموعد",
    "patient_unsuitable": "الموعد غير مناسب للمريض",
    "mentor_confirm": "تأكيد الموعد",
    "mentor_unsuitable": "الموعد غير مناسب",
    "schedule_delegated": "تحديد موعد الجلسة المحالة",
    "schedule": "تحديد موعد الجلسة",
    "delegate": "إحالة الجلسة إلى مرشد آخر",
    "start": "بدء الجلسة",
    "consent": "موافقة المريض",
    "baseline": "المقياس القبلي",
    "summary": "ملخص الجلسة",
    "complete": "إكمال الجلسة",
    "cancel": "إلغاء الجلسة",
}


def available_actions(session: dict[str, Any], user, *, patient_active: bool = True,
                      journey_open: bool = True, baseline_done: bool = True) -> list[str]:
    acts: list[str] = []
    first = is_first_session(session)
    can_open_new_work = patient_active and (journey_open or first)
    if can_patient_confirm(session, user):
        acts += ["patient_confirm", "patient_unsuitable"]
    if can_mentor_confirm(session, user):
        acts += ["mentor_confirm", "mentor_unsuitable"]
    if can_open_new_work and can_schedule_delegated_session(session, user):
        acts.append("schedule_delegated")
    if can_open_new_work and can_schedule_session(session, user):
        acts.append("schedule")
    if can_open_new_work and can_start_session(session, user):
        acts.append("start")
    if can_write_summary(session, user):
        if first:
            acts += ["consent", "baseline"]
        acts.append("summary")
        acts.append("complete")
    if can_open_new_work and can_delegate_session(session, user):
        acts.append("delegate")
    if can_cancel_session(session, user):
        acts.append("cancel")
    return acts


def executing_mentor(session: dict[str, Any]) -> str:
    return executing_mentor_id(session)
