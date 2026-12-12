from __future__ import annotations

from dataclasses import dataclass

from config.settings import ROLE_ADMIN, ROLE_UNREGISTERED, ROLE_USER, AppSettings
from database.base import Repository


@dataclass(frozen=True)
class UserContext:
    email: str
    role: str
    mentor_id: str = ""
    mentor_name: str = ""
    provider_agreement_status: str = ""

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def is_mentor(self) -> bool:
        return self.role == ROLE_USER and bool(self.mentor_id)

    @property
    def agreement_ok(self) -> bool:
        return self.is_admin or self.provider_agreement_status == "موافق"


class AuthService:
    def __init__(self, repo: Repository, settings: AppSettings):
        self.repo = repo
        self.settings = settings

    def resolve(self, email: str) -> UserContext:
        email = (email or "").strip().lower()
        if self.settings.is_admin(email):
            return UserContext(email=email, role=ROLE_ADMIN)
        mentors = self.repo.rows("Mentors")
        mentor = next(
            (m for m in mentors if str(m.get("Official_Email", "")).strip().lower() == email),
            None,
        )
        if not mentor:
            return UserContext(email=email, role=ROLE_UNREGISTERED)
        return UserContext(
            email=email,
            role=ROLE_USER,
            mentor_id=str(mentor.get("Mentor_ID", "")),
            mentor_name=str(mentor.get("Full_Name", "")),
            provider_agreement_status=str(mentor.get("Provider_Agreement_Status", "")),
        )
