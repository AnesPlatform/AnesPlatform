from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from config.settings import ARABIC_WEEKDAYS
from core.errors import ValidationError
from core.utils import combine_date_time, fmt_date, fmt_datetime, fmt_time, new_id, parse_date, parse_datetime, parse_time, split_multi, truthy
from database.base import Repository


class SchedulingService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def add_availability(self, mentor_id: str, delivery_mode: str, facility_id: str, days: list[str], times: list[str], effective_from: date, max_daily_sessions: int | None = None) -> str:
        availability_id = new_id()
        effective_to = effective_from + timedelta(days=7)
        self.repo.append("توافر المرشدين", {
            "Availability_ID": availability_id,
            "Mentor_ID": mentor_id,
            "Delivery_Mode": delivery_mode,
            "Facility_ID": facility_id if delivery_mode == "حضوري" else "",
            "Available_Days": " , ".join(days),
            "Available_Times": " , ".join(times),
            "Max_Daily_Sessions": max_daily_sessions or "",
            "Effective_From": fmt_date(effective_from),
            "Effective_To": fmt_date(effective_to),
            "Is_Active": True,
            "Updated_At": fmt_datetime(datetime.now()),
        })
        self.generate_slots_for_availability(availability_id)
        return availability_id

    def generate_slots_for_availability(self, availability_id: str) -> int:
        av = self.repo.get("توافر المرشدين", availability_id)
        if not av:
            raise ValidationError("سجل التوافر غير موجود")
        if not truthy(av.get("Is_Active")):
            return 0
        start = parse_date(av.get("Effective_From"))
        end = parse_date(av.get("Effective_To"))
        if not start:
            raise ValidationError("تاريخ بداية سريان التوافر غير صالح")
        end = end or (start + timedelta(days=7))
        days = set(split_multi(av.get("Available_Days")))
        times = [parse_time(x) for x in split_multi(av.get("Available_Times"))]
        times = [t for t in times if t]
        existing = {str(r.get("Slot_ID")) for r in self.repo.rows("المواعيد المتاحة")}
        created = 0
        d = start
        while d <= end:
            if ARABIC_WEEKDAYS[d.weekday()] in days:
                for t in times:
                    slot_id = f"{av.get('Mentor_ID')}-{availability_id}-{d:%Y%m%d}-{t:%H%M}"
                    if slot_id in existing:
                        continue
                    dt = combine_date_time(d, t)
                    self.repo.append("المواعيد المتاحة", {
                        "Slot_ID": slot_id,
                        "Provider_ID": av.get("Mentor_ID", ""),
                        "Availability_ID": availability_id,
                        "Delivery_Mode": av.get("Delivery_Mode", ""),
                        "Facility_ID": av.get("Facility_ID", "") if av.get("Delivery_Mode") == "حضوري" else "",
                        "Slot_Date": fmt_date(d),
                        "Slot_Time": fmt_time(t),
                        "Slot_DateTime": fmt_datetime(dt),
                        "Booking_Record_ID": "",
                        "Is_Active": True,
                    })
                    existing.add(slot_id)
                    created += 1
            d += timedelta(days=1)
        return created

    def effective_provider_id(self, session: dict[str, Any]) -> str:
        if str(session.get("Delegation_Status")) == "محالة" and str(session.get("Delegated_To_Mentor_ID", "")).strip():
            return str(session.get("Delegated_To_Mentor_ID"))
        return str(session.get("Mentor_ID", ""))

    def available_slots(self, provider_id: str, delivery_mode: str, patient_facility_id: str = "", from_dt: datetime | None = None, include_booking_id: str = "") -> list[dict[str, Any]]:
        from_dt = from_dt or datetime.now()
        rows = []
        for slot in self.repo.rows("المواعيد المتاحة"):
            if str(slot.get("Provider_ID")) != provider_id:
                continue
            if str(slot.get("Delivery_Mode")) != delivery_mode:
                continue
            if delivery_mode == "حضوري" and str(slot.get("Facility_ID")) != str(patient_facility_id):
                continue
            if not truthy(slot.get("Is_Active")):
                continue
            booking = str(slot.get("Booking_Record_ID", "")).strip()
            if booking and booking != include_booking_id:
                continue
            dt = parse_datetime(slot.get("Slot_DateTime"))
            if not dt:
                d = parse_date(slot.get("Slot_Date")); t = parse_time(slot.get("Slot_Time"))
                dt = combine_date_time(d, t) if d and t else None
            if dt and dt < from_dt and booking != include_booking_id:
                continue
            rows.append(slot)
        return sorted(rows, key=lambda r: parse_datetime(r.get("Slot_DateTime")) or datetime.max)

    def book_slot(self, slot_id: str, session_id: str) -> None:
        slot = self.repo.get("المواعيد المتاحة", slot_id)
        if not slot:
            raise ValidationError("الموعد غير موجود")
        current = str(slot.get("Booking_Record_ID", "")).strip()
        if current and current != session_id:
            raise ValidationError("الموعد محجوز بالفعل")
        self.repo.update("المواعيد المتاحة", slot_id, {
            "Booking_Record_ID": session_id,
            "Is_Active": True,
        })

    def release_slot_for_session(self, session_id: str) -> int:
        released = 0
        for slot in self.repo.rows("المواعيد المتاحة"):
            if str(slot.get("Booking_Record_ID", "")) == session_id:
                self.repo.update("المواعيد المتاحة", slot.get("Slot_ID"), {
                    "Booking_Record_ID": "",
                    "Is_Active": True,
                })
                released += 1
        return released
