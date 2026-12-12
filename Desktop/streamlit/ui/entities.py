"""تعريف الكيانات وعلاقاتها لصفحات التفاصيل واللوحات المترابطة."""
from __future__ import annotations

# المفتاح الأجنبي → نوع الكيان الذي يُفتح عند النقر
FK_ENTITY = {
    "Patient_ID": "patient",
    "Mentor_ID": "mentor", "Primary_Mentor_ID": "mentor", "Delegated_To_Mentor_ID": "mentor",
    "Original_Mentor_ID": "mentor", "Assigned_Mentor_ID": "mentor", "Referring_Mentor_ID": "mentor",
    "Provider_ID": "mentor",
    "Plan_ID": "plan", "Plan_Code": "plan",
    "Plan_Assignment_ID": "plan_assignment", "Related_Plan_Assignment_ID": "plan_assignment",
    "Slot_ID": "slot",
    "Support_Session_Record_ID": "session", "Related_Session_Record_ID": "session", "Booking_Record_ID": "session",
    "Special_Request_ID": "scale_request",
    "Primary_Mentor_Assignment_ID": "transfer",
}

ENTITIES: dict[str, dict] = {
    "patient": {"sheet": "Patients", "key": "Patient_ID", "title": "المريض", "name": "الاسم"},
    "mentor": {"sheet": "Mentors", "key": "Mentor_ID", "title": "مقدم الخدمة", "name": "Full_Name"},
    "session": {"sheet": "سجل جلسات الدعم", "key": "Support_Session_Record_ID", "title": "جلسة دعم"},
    "plan": {"sheet": "الخطط المعتمدة", "key": "Plan_ID", "title": "الخطة", "name": "اسم الخطة"},
    "transfer": {"sheet": "إسناد المرشد", "key": "Mentor_Assignment_ID", "title": "إسناد/نقل مرشد"},
    "plan_assignment": {
        "sheet": "إسناد الخطط", "key": "Assignment_ID", "title": "خطة مسندة",
        "relations": [("جلسات هذه الخطة", "session", "سجل جلسات الدعم", "Plan_Assignment_ID",
                       ["Plan_Session_ID", "Session_Date", "Scheduled_Start_At", "Session_Status", "Mentor_ID"])],
    },
    "assessment": {
        "sheet": "سجل الإجابات", "key": "Assessment_ID", "title": "قياس المؤشرات",
        "relations": [
            ("النتيجة", None, "نتائج المؤشرات", "Assessment_ID", None),
            ("الخطط المقترحة", "plan", "الخطط المقترحه", "Assessment_ID", ["Plan_ID", "Rule_ID", "Created_At"]),
            ("الإجابات", None, "إجابات المؤشرات", "Assessment_ID", ["Indicator_Code", "Question_Code", "Response_1_5"]),
        ],
    },
    "indicator_result": {"alias": "assessment"},
    "scale_request": {
        "sheet": "طلبات المقاييس التخصصية", "key": "Special_Request_ID", "title": "طلب مقياس تخصصي",
        "relations": [
            ("النتيجة", "scale_result", "نتائج المقاييس التخصصية", "Special_Request_ID",
             ["Score", "Subscale_Summary", "Interpretation_Note", "Mentor_Review_Status"]),
            ("الإجابات", None, "إجابات المقاييس التخصصية", "Special_Request_ID", ["Special_Item_ID", "Answer_Value", "Answered_At"]),
        ],
    },
    "scale_result": {"sheet": "نتائج المقاييس التخصصية", "key": "Special_Result_ID", "title": "نتيجة مقياس تخصصي"},
    "professional": {
        "sheet": "تطبيقات التقييم المهني", "key": "Assessment_ID", "title": "تقييم مهني",
        "relations": [
            ("النتائج", None, "نتائج التقييم المهني", "Assessment_ID", ["Domain", "Raw_Score", "Mean_Score", "Interpretation"]),
            ("الإجابات", None, "إجابات التقييم المهني", "Assessment_ID", ["Question_ID", "Answer_Number", "Answer_Text"]),
        ],
    },
    "recommendation": {"sheet": "توصيات الوصفات", "key": "Recommendation_ID", "title": "توصية وصفة شرعية"},
    "visit": {"sheet": "الزيارات", "key": "Visit_ID", "title": "زيارة"},
    "referral": {"sheet": "إحالات الخدمات التخصصية", "key": "Referral_ID", "title": "إحالة خدمة تخصصية"},
    "slot": {
        "sheet": "المواعيد المتاحة", "key": "Slot_ID", "title": "موعد متاح",
        "relations": [("الجلسة المحجوزة", "session", "سجل جلسات الدعم", "Slot_ID",
                       ["Patient_ID", "Session_Status", "Session_Date"])],
    },
}

# سجلات المريض المرتبطة: (العنوان، الكيان، الورقة، عمود المريض، المعرّف، الأعمدة)
PATIENT_RELATIONS = [
    ("الخطط المسندة", "plan_assignment", "إسناد الخطط", "Patient_ID", "Assignment_ID",
     ["Plan_ID", "Status", "Start_Date", "End_Date", "Followup_Status"]),
    ("الجلسات", "session", "سجل جلسات الدعم", "Patient_ID", "Support_Session_Record_ID",
     ["Plan_Session_ID", "Session_Date", "Scheduled_Start_At", "Session_Status", "Mentor_ID", "Delegated_To_Mentor_ID"]),
    ("قياسات المؤشرات", "assessment", "سجل الإجابات", "Patient_ID", "Assessment_ID", ["Stage", "Created_At", "Created_By"]),
    ("المقاييس التخصصية", "scale_request", "طلبات المقاييس التخصصية", "Patient_ID", "Special_Request_ID",
     ["Special_Scale_Code", "Status", "Requested_At", "Completed_At"]),
    ("التقييمات المهنية", "professional", "تطبيقات التقييم المهني", "Patient_ID", "Assessment_ID",
     ["Tool_ID", "Assessment_Status", "Assessment_Date"]),
    ("توصيات الوصفات", "recommendation", "توصيات الوصفات", "Patient_ID", "Recommendation_ID",
     ["Prescription_ID", "Recommended_At", "Send_Status"]),
    ("إسناد المرشد وطلبات النقل", "transfer", "إسناد المرشد", "Patient_ID", "Mentor_Assignment_ID",
     ["Mentor_ID", "Is_Primary", "Status", "Assigned_At", "Ended_At"]),
    ("الزيارات", "visit", "الزيارات", "Patient_ID", "Visit_ID", ["Visit_Start_At", "Mentor_ID", "Visit_Status"]),
]


def resolve(entity: str) -> tuple[str, dict]:
    spec = ENTITIES.get(entity, {})
    if "alias" in spec:
        return spec["alias"], ENTITIES[spec["alias"]]
    return entity, spec
