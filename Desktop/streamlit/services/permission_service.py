"""الصلاحيات المركزية. لا تُكرر شروط الصلاحيات في الصفحات؛ استدعِ هذه الدوال."""
from __future__ import annotations

from typing import Any

from config.settings import ACTIVE_ASSIGNMENT, DELEGATION_ACTIVE, PENDING_ASSIGNMENT
from core.errors import PermissionDenied
from core.utils import truthy


def is_primary_mentor(user, patient: dict[str, Any] | None) -> bool:
    return bool(patient) and bool(getattr(user, "mentor_id", "")) and str(patient.get("Primary_Mentor_ID", "")) == user.mentor_id


def can_view_patient(user, patient: dict[str, Any] | None, repo=None) -> bool:
    if not patient:
        return False
    if user.is_admin:
        return True
    if is_primary_mentor(user, patient):
        return True
    if repo is not None and user.mentor_id:
        pid = str(patient.get("Patient_ID"))
        return any(str(a.get("Patient_ID")) == pid and str(a.get("Mentor_ID")) == user.mentor_id
                   and str(a.get("Status")) == ACTIVE_ASSIGNMENT and truthy(a.get("Is_Primary"))
                   for a in repo.rows("إسناد المرشد"))
    return False


def can_manage_patient(user, patient: dict[str, Any] | None) -> bool:
    """إجراءات الرحلة العلاجية: الآدمن أو المرشد الأساسي."""
    return bool(patient) and (user.is_admin or is_primary_mentor(user, patient))


def can_update_patient_status(user, patient: dict[str, Any] | None) -> bool:
    return can_manage_patient(user, patient)


def can_request_transfer(user, patient: dict[str, Any] | None) -> bool:
    return can_manage_patient(user, patient)


def can_decide_transfer(user, request: dict[str, Any] | None) -> bool:
    if not request or str(request.get("Status")) != PENDING_ASSIGNMENT:
        return False
    return user.is_admin or (bool(user.mentor_id) and str(request.get("Mentor_ID")) == user.mentor_id)


def is_delegated(session: dict[str, Any]) -> bool:
    return str(session.get("Delegation_Status", "")) == DELEGATION_ACTIVE and bool(str(session.get("Delegated_To_Mentor_ID", "")).strip())


def executing_mentor_id(session: dict[str, Any]) -> str:
    """منفذ الجلسة: المحال إليه في الإحالة النشطة، وإلا صاحب الجلسة Mentor_ID."""
    if is_delegated(session):
        return str(session.get("Delegated_To_Mentor_ID"))
    return str(session.get("Mentor_ID", ""))


def is_executing_mentor(user, session: dict[str, Any]) -> bool:
    return bool(getattr(user, "mentor_id", "")) and executing_mentor_id(session) == user.mentor_id


def can_view_session(user, session: dict[str, Any] | None) -> bool:
    if not session:
        return False
    if user.is_admin:
        return True
    mid = user.mentor_id
    if not mid:
        return False
    # المحال إليه يرى الجلسة التي أُحيلت إليه (وتبقى في سجله بعد تنفيذها)، دون الوصول لملف المريض كاملًا
    return mid in {str(session.get("Mentor_ID")), str(session.get("Original_Mentor_ID")),
                   str(session.get("Delegated_To_Mentor_ID"))}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PermissionDenied(message)
