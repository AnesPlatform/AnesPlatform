"""بيانات اختبار تحاكي بنية الشيت الحقيقية (أسماء الأوراق والأعمدة كما هي)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from database.in_memory import InMemoryRepository
from services.auth_service import UserContext

ADMIN = UserContext(email="admin@test.sa", role="Admin")
M1 = UserContext(email="m1@test.sa", role="User", mentor_id="M1", mentor_name="الشيخ أحمد", provider_agreement_status="موافق")
M2 = UserContext(email="m2@test.sa", role="User", mentor_id="M2", mentor_name="الشيخ خالد", provider_agreement_status="موافق")
M3 = UserContext(email="m3@test.sa", role="User", mentor_id="M3", mentor_name="مرشد آخر", provider_agreement_status="موافق")

IND_TEXTS = {
    "IND-01": ["أشعر بألم روحي", "أتساءل لماذا أصابني هذا"],
    "IND-02": ["أخاف من المستقبل", "يقلقني ما بعد الموت"],
    "IND-03": ["أجد الطمأنينة في الصلاة", "أشعر بقرب الله"],
    "IND-04": ["أرضى بما قدره الله", "أسلّم أمري لله"],
}


def _slots(mentor: str, mode: str, facility: str, days: int = 20):
    out = []
    base = date.today() + timedelta(days=1)
    for d in range(days):
        day = base + timedelta(days=d)
        for hh in (10, 12):
            dt = datetime.combine(day, datetime.min.time()).replace(hour=hh)
            out.append({"Slot_ID": f"{mentor}-{day:%Y%m%d}-{hh}{'H' if mode == 'حضوري' else 'R'}", "Provider_ID": mentor,
                        "Availability_ID": f"AV-{mentor}", "Delivery_Mode": mode, "Facility_ID": facility if mode == "حضوري" else "",
                        "Slot_Date": day.strftime("%m/%d/%Y"), "Slot_Time": f"{hh:02d}:00:00",
                        "Slot_DateTime": dt.strftime("%m/%d/%Y %H:%M:%S"), "Booking_Record_ID": "", "Is_Active": True})
    return out


def world(**kw) -> InMemoryRepository:
    questions = []
    for code, texts in IND_TEXTS.items():
        for n, t in enumerate(texts, 1):
            questions.append({"Indicator_Code": code, "المؤشر": code, "رقم السؤال": n, "نص السؤال": t,
                              "Question_Code": f"{code}-Q{n}", "الحالة": "مفعل", "التصحيح أو اتجاه القراءة": ""})
    data = {
        "Patients": [
            {"Patient_ID": "P1", "الاسم": "عبدالله محمد", "الجوال": "0500000001", "الجنس": "ذكر", "Facility_ID": "F1",
             "Patient_Location_Type": "داخل المستشفى", "File_Status": "نشط", "Life_Status": "حى",
             "Primary_Mentor_ID": "M1", "Primary_Mentor_Assignment_ID": "MA1", "Registered_At": "12/01/2026 09:00:00"},
        ],
        "Mentors": [
            {"Mentor_ID": "M1", "Full_Name": "الشيخ أحمد", "Official_Email": "m1@test.sa", "Provider_Agreement_Status": "موافق"},
            {"Mentor_ID": "M2", "Full_Name": "الشيخ خالد", "Official_Email": "m2@test.sa", "Provider_Agreement_Status": "موافق"},
            {"Mentor_ID": "M3", "Full_Name": "مرشد آخر", "Official_Email": "m3@test.sa", "Provider_Agreement_Status": "موافق"},
        ],
        "إسناد المرشد": [
            {"Mentor_Assignment_ID": "MA1", "Patient_ID": "P1", "Mentor_ID": "M1", "Is_Primary": True, "Status": "نشط",
             "Assigned_At": "12/01/2026 09:00:00", "Source": "إسناد المرشد تلقائيا", "Assignment_Scope": "أساسي"},
        ],
        "الجهات الصحية": [{"Facility_ID": "F1", "اسم العرض": "مستشفى الملك فهد"}],
        "تعريف المؤشرات": [
            {"Indicator_Code": "IND-01", "التسمية الرسمية": "الألم الروحي", "اتجاه الاحتياج": "الأعلى = احتياج أعلى", "الخطة الأساسية": "PL1"},
            {"Indicator_Code": "IND-02", "التسمية الرسمية": "القلق الوجودي", "اتجاه الاحتياج": "الأعلى = احتياج أعلى", "الخطة الأساسية": "PL2"},
            {"Indicator_Code": "IND-03", "التسمية الرسمية": "الطمأنينة الإيمانية", "اتجاه الاحتياج": "الأدنى = احتياج أعلى", "الخطة الأساسية": "PL3"},
            {"Indicator_Code": "IND-04", "التسمية الرسمية": "الرضا والتسليم", "اتجاه الاحتياج": "الأدنى = احتياج أعلى", "الخطة الأساسية": "PL4"},
        ],
        "قواعد الربط": [
            {"Rule_ID": "RULE-IND-01-HIGH", "Indicator_Code": "IND-01", "Min_Score": 3.6, "Max_Score": 5.0, "الخطة 1": "PL1", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-IND-02-HIGH", "Indicator_Code": "IND-02", "Min_Score": 3.6, "Max_Score": 5.0, "الخطة 1": "PL2", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-IND-03-LOW", "Indicator_Code": "IND-03", "Min_Score": 1.0, "Max_Score": 2.4, "الخطة 1": "PL3", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-IND-04-LOW", "Indicator_Code": "IND-04", "Min_Score": 1.0, "Max_Score": 2.4, "الخطة 1": "PL4", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-DUAL", "الخطة 1": "PLM", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-MULTI", "الخطة 1": "PL5", "الحالة": "مفعل"},
            {"Rule_ID": "RULE-NO-NEED", "الخطة 1": "PL6", "الحالة": "مفعل"},
        ],
        "أسئلة المؤشرات": questions, "إجابات المؤشرات": [], "نتائج المؤشرات": [], "الخطط المقترحه": [], "سجل الإجابات": [],
        "الخطط المعتمدة": [
            {"Plan_ID": "PL1", "اسم الخطة": "الاحتواء والأمان", "Session_Gap_Days": 5, "Mentor_May_Close_Early": True},
            {"Plan_ID": "PL6", "اسم الخطة": "التعزيز", "Session_Gap_Days": 5, "Mentor_May_Close_Early": False},
        ],
        "جلسات الخطط": [
            {"Session_ID": "PL1-S01", "Plan_Code": "PL1", "Session_No": 1, "عنوان الجلسة": "المرض والعقوبة ولوم النفس"},
            {"Session_ID": "PL1-S02", "Plan_Code": "PL1", "Session_No": 2, "عنوان الجلسة": "الطمأنينة بذكر الله"},
            {"Session_ID": "PL6-S01", "Plan_Code": "PL6", "Session_No": 1, "عنوان الجلسة": "تعزيز"},
        ],
        "إسناد الخطط": [], "سجل جلسات الدعم": [], "توافر المرشدين": [],
        "المواعيد المتاحة": _slots("M1", "حضوري", "F1") + _slots("M1", "عن بعد", "") + _slots("M2", "حضوري", "F1") + _slots("M2", "عن بعد", ""),
        "المقاييس التخصصية": [{"Special_Scale_Code": "SPA-05", "اسم المقياس": "مقياس المشقة"}],
        "أسئلة المقاييس التخصصية": [
            {"Special_Item_ID": "S5-1", "Special_Scale_Code": "SPA-05", "رقم البند": 1, "نص البند": "بند 1", "طريقة الإجابة": "1-3", "التصحيح أو اتجاه القراءة": ""},
            {"Special_Item_ID": "S5-2", "Special_Scale_Code": "SPA-05", "رقم البند": 2, "نص البند": "بند 2", "طريقة الإجابة": "1-3", "التصحيح أو اتجاه القراءة": "عكسي"},
        ],
        "طلبات المقاييس التخصصية": [], "إجابات المقاييس التخصصية": [], "نتائج المقاييس التخصصية": [],
        "تعريف التقييمات المهنية": [], "أسئلة التقييمات المهنية": [], "تطبيقات التقييم المهني": [], "إجابات التقييم المهني": [],
        "نتائج التقييم المهني": [], "الزيارات": [], "سجل التدقيق": [],
    }
    data.update(kw.pop("data", {}))
    return InMemoryRepository(data, **kw)
