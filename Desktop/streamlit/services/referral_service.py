from __future__ import annotations

from datetime import datetime

from core.utils import fmt_datetime, new_id
from database.base import Repository


class ReferralService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def create(self, patient_id: str, mentor_id: str, service_id: str, provider_id: str = "", reason: str = "") -> str:
        referral_id = new_id()
        self.repo.append("إحالات الخدمات التخصصية", {
            "Referral_ID": referral_id,
            "Patient_ID": patient_id,
            "Referring_Mentor_ID": mentor_id,
            "Service_ID": service_id,
            "Referred_To_Provider_ID": provider_id,
            "Referral_Reason": reason,
            "Referral_Status": "قيد الانتظار",
            "Created_At": fmt_datetime(datetime.now()),
            "Completed_At": "",
            "Provider_Recommendation": "",
        })
        return referral_id
