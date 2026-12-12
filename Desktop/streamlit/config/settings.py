from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1DnfqkqCT_npB30Nj5hOdnj9Pu0vjyfzzYp5745ceiaA/edit?gid=1270721781#gid=1270721781"
)

ROLE_ADMIN = "Admin"
ROLE_USER = "User"
ROLE_UNREGISTERED = "Unregistered"

ACTIVE_ASSIGNMENT = "نشط"
ENDED_ASSIGNMENT = "منتهي"
PENDING_ASSIGNMENT = "قيد الانتظار"
PRIMARY_SCOPE = "أساسي"

SESSION_CONFIRMED = "مؤكد"
SESSION_IN_PROGRESS = "قيد التنفيذ"
SESSION_COMPLETED = "مكتملة"
SESSION_DELEGATED_WAITING = "محالة - بانتظار تحديد الموعد"
SESSION_CANCELLED = "ملغاة"
SESSION_UNSUITABLE_PATIENT = "موعد غير مناسب للمريض"
SESSION_UNSUITABLE_MENTOR = "موعد غير مناسب للمرشد"

DELEGATION_ACTIVE = "محالة"
DELEGATION_ENDED = "منتهية"

PENDING_SESSION_STATUSES = {
    "بانتظار موافقة المريض",
    "بانتظار تأكيد المرشد",
    "بانتظار تأكيد المريض",
    "مؤكد من المرشد",
    SESSION_DELEGATED_WAITING,
}
PROGRESSED_SESSION_STATUSES = {
    SESSION_CONFIRMED,
    "مؤكد من المريض",
    SESSION_IN_PROGRESS,
    SESSION_COMPLETED,
}
RELEASING_SESSION_STATUSES = {
    SESSION_CANCELLED,
    SESSION_UNSUITABLE_PATIENT,
    SESSION_UNSUITABLE_MENTOR,
}

INDICATOR_CODES = ("IND-01", "IND-02", "IND-03", "IND-04")

# ---------------------------------------------------------------------------
# حالة المريض
# ---------------------------------------------------------------------------
FILE_ACTIVE = "نشط"
FILE_CLOSED = "مغلق"
FILE_STATUS_OPTIONS = (FILE_ACTIVE, FILE_CLOSED)
LIFE_ALIVE = "حى"          # القيمة المستخدمة فعليًا في البيانات الحالية
LIFE_DECEASED = "متوفى"
LIFE_ALIVE_ALIASES = {"حى", "حي", "على قيد الحياة"}
LIFE_STATUS_OPTIONS = (LIFE_ALIVE, LIFE_DECEASED)
DEATH_CLOSURE_REASON = "وفاة المريض"   # يُستخدم تلقائيًا فقط إن كان موجودًا مسبقًا ضمن قيم Closure_Reason
# قرار أعمال: المريض المتوفى لا يبقى ملفه نشطًا. اجعلها False إن كانت سياسة الجمعية تسمح بغير ذلك.
DECEASED_REQUIRES_CLOSED_FILE = True

# ---------------------------------------------------------------------------
# المراحل والجلسة الأولى
# ---------------------------------------------------------------------------
STAGE_BASELINE = "قبلي"
STAGE_POST = "بعدي"
BASELINE_STAGES = {"قبلي", "ابتدائي", "مقياس ابتدائي", "Pre", "PRE", "pre", "Baseline"}
POST_STAGES = {"بعدي", "نهائي", "Post", "POST", "post"}
FIRST_SESSION_TYPE = "الجلسة الأولى"
PLAN_SESSION_TYPE = "جلسة خطة"
SESSION_UNBOOKED = "غير محجوزة"
SESSION_AWAITING_PATIENT = "بانتظار موافقة المريض"
SESSION_AWAITING_MENTOR = "بانتظار تأكيد المرشد"
RESCHEDULABLE_STATUSES = {SESSION_UNBOOKED, "بانتظار تحديد الموعد", "موعد غير مناسب للمريض", "موعد غير مناسب للمرشد"}

# ---------------------------------------------------------------------------
# الخطط
# ---------------------------------------------------------------------------
PLAN_IN_PROGRESS = "IN Progress"   # القيمة المستخدمة فعليًا في إسناد الخطط
PLAN_CLOSED_STATUSES = {"Completed", "مكتملة", "مغلقة", "ملغاة", "Cancelled"}
PLAN_COMPLETED = "مكتملة"
PLAN_CLOSE_EARLY_REASON = "إغلاق مبكر بقرار المرشد"
PLAN_CLOSE_DONE_REASON = "اكتمال جلسات الخطة"
FOLLOWUP_ACTIVE = "نشطة"

# ---------------------------------------------------------------------------
# النقل
# ---------------------------------------------------------------------------
TRANSFER_REJECTED = "مرفوض"

# Fallback URLs recovered from the user-provided prescription list. The live sheet remains authoritative.
PRESCRIPTION_LINK_FALLBACK = {
    "RX-001": "https://drive.google.com/open?id=1RO7hhP2fA14IcTGqjsJBoKHp1WeBlrWt&usp=drive_copy",
    "RX-002": "https://drive.google.com/open?id=1tWxztOxWS3ir4kMNNu6rStZMraAT3LxS&usp=drive_copy",
    "RX-003": "https://drive.google.com/open?id=1fXxBrcUptYPvUqhjenSBiIl0OVkedZkh&usp=drive_copy",
    "RX-004": "https://drive.google.com/open?id=1iZqEkihOsuF4w6fgt437zLpbVAtIULe2&usp=drive_copy",
    "RX-005": "https://drive.google.com/open?id=1V4MHxTqYBNLqAug8baYNe9TF_du8BUZf&usp=drive_copy",
    "RX-006": "https://drive.google.com/open?id=1fxGyr92iPB2jFH7i1HilmaCPYhd-0suU&usp=drive_copy",
    "RX-007": "https://drive.google.com/open?id=1jtKGYNjMVZE4FN4-Rdc_KCy8Zc5SInQk&usp=drive_copy",
    "RX-008": "https://drive.google.com/open?id=1c0jjG4KPYSIXptp1OJphIjMR7IY_nTgo&usp=drive_copy",
    "RX-009": "https://drive.google.com/open?id=1WU9Ed6xmxDPD8U30sCMt3Kgx0_N0LyD7&usp=drive_copy",
    "RX-010": "https://drive.google.com/open?id=1EIrXoclwWD9nT5snOdnwNw9XwML0xQi4&usp=drive_copy",
    "RX-011": "https://drive.google.com/open?id=1OW4qx1vIwtaP_AnZ4ccLog6he0L2Xe--&usp=drive_copy",
    "RX-012": "https://drive.google.com/open?id=1lfbq7jp9X3OmKzKeWn7TIiknh60JwKhd&usp=drive_copy",
    "RX-013": "https://drive.google.com/open?id=1Wz5hRO1J-Z1sqcDFwewh-KMbf9Gzizjb&usp=drive_copy",
    "RX-014": "https://drive.google.com/open?id=1EuLRxg6vxbUgCuw7VaHWIDCmQw0aRAEK&usp=drive_copy",
    "RX-015": "https://drive.google.com/open?id=1lR7ydCF15hIangr8myQpvCQzsWBFgU4G&usp=drive_copy",
    "RX-016": "https://drive.google.com/open?id=1sX1PP_RDCj7NSl1KDeNEjstQO-aJ5B2K&usp=drive_copy",
    "RX-017": "https://drive.google.com/open?id=13-q8Qx-9mFwGnC6kVKsMts06Fpbu1iVr&usp=drive_copy",
}

ARABIC_WEEKDAYS = {
    0: "الاثنين",
    1: "الثلاثاء",
    2: "الأربعاء",
    3: "الخميس",
    4: "الجمعة",
    5: "السبت",
    6: "الأحد",
}

@dataclass(frozen=True)
class AppSettings:
    spreadsheet_url: str = SPREADSHEET_URL
    admin_emails: tuple[str, ...] = ()
    dev_email: str = ""
    allow_dev_login: bool = False
    whatsapp_mode: str = "webhook"
    whatsapp_webhook_url: str = ""

    def is_admin(self, email: str) -> bool:
        e = (email or "").strip().lower()
        return e in {x.strip().lower() for x in self.admin_emails}


def tuple_from_iterable(values: Iterable[str] | None) -> tuple[str, ...]:
    return tuple(str(v).strip() for v in (values or ()) if str(v).strip())
