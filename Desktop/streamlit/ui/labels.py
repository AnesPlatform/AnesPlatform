"""قاموس التعريب المركزي لواجهة أنيس.

أسماء الأوراق والأعمدة في Google Sheets تبقى كما هي دون أي تغيير؛
هذا الملف يترجم ما يظهر للمستخدم فقط (رؤوس الجداول، القيم، أسماء الأوراق).
"""
from __future__ import annotations

import re
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# أسماء الأوراق ذات الأسماء الإنجليزية
# ---------------------------------------------------------------------------
SHEET_LABELS: dict[str, str] = {
    "Services": "الخدمات",
    "Patients": "المرضى",
    "Doctors": "الأطباء",
    "Mentors": "مقدمو الخدمة",
    "تركيب PL5": "تركيب الخطة الشاملة (PL5)",
}

# ---------------------------------------------------------------------------
# أسماء المؤشرات (احتياطية؛ الأولوية لعمود «التسمية الرسمية» في تعريف المؤشرات)
# ---------------------------------------------------------------------------
INDICATOR_FALLBACK_NAMES: dict[str, str] = {
    "IND-01": "المؤشر الأول",
    "IND-02": "المؤشر الثاني",
    "IND-03": "المؤشر الثالث",
    "IND-04": "المؤشر الرابع",
}

# ---------------------------------------------------------------------------
# رؤوس الأعمدة
# ---------------------------------------------------------------------------
COLUMN_LABELS: dict[str, str] = {
    # المعرّفات
    "Access_ID": "رقم الدخول",
    "Answer_ID": "رقم الإجابة",
    "Approval_Record_ID": "رقم سجل الاعتماد",
    "Assessment_ID": "رقم القياس",
    "Assignment_ID": "رقم إسناد الخطة",
    "Availability_ID": "رقم التوافر",
    "Batch_ID": "رقم الدفعة",
    "Booking_Record_ID": "رقم سجل الحجز",
    "Campaign_ID": "رقم الحملة",
    "Category_Code": "رمز الفئة",
    "Composition_Item_ID": "رقم بند التركيب",
    "Content_ID": "رقم المحتوى",
    "Doctor_ID": "رقم الطبيب",
    "Facility_ID": "المنشأة الصحية",
    "Followup_Trigger_ID": "رقم محفّز المتابعة",
    "Indicator_Code": "المؤشر",
    "Indicator_ID": "رقم المؤشر",
    "Link_Code": "رمز الرابط",
    "Mentor_Assignment_ID": "رقم إسناد المرشد",
    "Mentor_Decision_ID": "رقم قرار المرشد",
    "Mentor_ID": "المرشد",
    "Message_Code": "رمز الرسالة",
    "Patient_ID": "المريض",
    "Plan_Assignment_ID": "رقم إسناد الخطة",
    "Plan_Code": "رمز الخطة",
    "Plan_ID": "الخطة",
    "Plan_Session_ID": "جلسة الخطة",
    "Plan_Version_ID": "رقم إصدار الخطة",
    "Prescription_ID": "رقم الوصفة",
    "Primary_Mentor_Assignment_ID": "رقم إسناد المرشد الأساسي",
    "Primary_Mentor_ID": "المرشد الأساسي",
    "Provider_ID": "مقدم الخدمة",
    "QR_ID": "رقم رمز الاستجابة",
    "Question_Code": "رمز السؤال",
    "Question_ID": "رقم السؤال",
    "Recommendation_ID": "رقم التوصية",
    "Referral_ID": "رقم الإحالة",
    "Referred_To_Provider_ID": "المحال إليه",
    "Referring_Mentor_ID": "المرشد المحيل",
    "Related_Plan_Assignment_ID": "إسناد الخطة المرتبط",
    "Related_Session_Record_ID": "الجلسة المرتبطة",
    "Result_ID": "رقم النتيجة",
    "Rule_ID": "قاعدة الربط",
    "Service_ID": "رقم الخدمة",
    "Session_ID": "رقم الجلسة",
    "Slot_ID": "رقم الموعد",
    "Source_ID": "رقم المصدر",
    "Source_Plan_ID": "الخطة المصدر",
    "Special_Answer_ID": "رقم إجابة المقياس",
    "Special_Item_ID": "رقم بند المقياس",
    "Special_Request_ID": "رقم طلب المقياس",
    "Special_Result_ID": "رقم نتيجة المقياس",
    "Special_Scale_Code": "المقياس التخصصي",
    "Support_Session_Record_ID": "رقم الجلسة",
    "Tool_ID": "الأداة",
    "Trigger_ID": "رقم المحفّز",
    "Visit_ID": "رقم الزيارة",
    "Assigned_Mentor_ID": "المرشد المُسند",
    "Delegated_To_Mentor_ID": "المرشد المحال إليه",
    "Original_Mentor_ID": "المرشد الأصلي",
    # بيانات الأشخاص
    "Full_Name": "الاسم الكامل",
    "Gender": "الجنس",
    "Mobile": "الجوال",
    "Official_Email": "البريد الرسمي",
    "City": "المدينة",
    "Region": "المنطقة",
    "Qualification": "المؤهل",
    "Specialty": "التخصص",
    "Graduation_Institution": "جهة التخرج",
    "Role_Type": "نوع الدور",
    "Account_Status": "حالة الحساب",
    "Authorized_Services": "الخدمات المخوّلة",
    "Assigned_Facilities": "المنشآت المسندة",
    "Counseling_Experience": "الخبرة في الإرشاد",
    "Palliative_Care_Experience": "الخبرة في الرعاية التلطيفية",
    "Palliative_Care_Experience_Duration": "مدة الخبرة في الرعاية التلطيفية",
    "Professional_Classification": "التصنيف المهني",
    "Classification_Number": "رقم التصنيف",
    "Classification_Expiry": "انتهاء التصنيف",
    "Professional_Restrictions": "القيود المهنية",
    "Related_Courses": "الدورات ذات الصلة",
    "Training_Completed": "أنهى التدريب",
    "CV_File_Link": "رابط السيرة الذاتية",
    "Certificates_File_Link": "رابط الشهادات",
    "Confidentiality_Agreement": "اتفاقية السرية",
    "Data_Protection_Consent": "الموافقة على حماية البيانات",
    "Scope_Commitment": "الالتزام بنطاق الخدمة",
    "Provider_Agreement_Status": "حالة اتفاقية مقدم الخدمة",
    "Provider_Agreement_At": "تاريخ الموافقة على الاتفاقية",
    "Provider_Agreement_Version": "نسخة الاتفاقية",
    "Provider_Recommendation": "توصية مقدم الخدمة",
    "Max_Daily_Sessions": "الحد الأقصى للجلسات يوميًا",
    # المريض
    "Patient_Location_Type": "مكان تواجد المريض",
    "Registration_Source": "مصدر التسجيل",
    "Contact_Channel": "قناة التواصل",
    "File_Status": "حالة الملف",
    "Registered_At": "تاريخ التسجيل",
    "Last_Updated_At": "آخر تحديث",
    "Mentor_Assigned_At": "تاريخ إسناد المرشد",
    "Mentor_Assignment_Status": "حالة إسناد المرشد",
    "Life_Status": "الحالة الحياتية",
    "Closure_Reason": "سبب الإغلاق",
    "Death_Date": "تاريخ الوفاة",
    "Death_Recorded_At": "تاريخ تسجيل الوفاة",
    "Death_Recorded_By": "سجّل الوفاة",
    "Patient_Condition": "حالة المريض",
    "Patient_Response": "استجابة المريض",
    "Relationship_Type": "نوع العلاقة",
    # الإسناد والحالة العامة
    "Assigned_At": "تاريخ الإسناد",
    "Assigned_By": "أسنده",
    "Assignment_Scope": "نطاق الإسناد",
    "Is_Primary": "أساسي؟",
    "Is_Active": "مفعّل؟",
    "Is_Required": "إلزامي؟",
    "Is_Current_Version": "الإصدار الحالي؟",
    "Is_Delegated": "محالة؟",
    "Status": "الحالة",
    "Operational_Status": "الحالة التشغيلية",
    "Change_Reason": "سبب التغيير",
    "Notes": "ملاحظات",
    "Review_Notes": "ملاحظات المراجعة",
    "Reviewed_By": "راجعه",
    "Approval_Status": "حالة الاعتماد",
    "Approved_At": "تاريخ الاعتماد",
    "Approved_By": "اعتمده",
    "Created_At": "تاريخ الإنشاء",
    "Created_By": "أنشأه",
    "Updated_At": "تاريخ التحديث",
    "Recorded_At": "تاريخ التسجيل",
    "Requested_At": "تاريخ الطلب",
    "Selected_At": "تاريخ الاختيار",
    "Selected_By": "اختاره",
    "Applied_By": "طبّقه",
    "Started_At": "تاريخ البدء",
    "Ended_At": "تاريخ الانتهاء",
    "Completed_At": "تاريخ الاكتمال",
    "Start_Date": "تاريخ البداية",
    "End_Date": "تاريخ النهاية",
    "Effective_From": "يسري من",
    "Effective_To": "يسري حتى",
    "Version": "الإصدار",
    "Legacy_Code": "الرمز القديم",
    "Source": "المصدر",
    "Source_File": "ملف المصدر",
    "Source_Editable_File": "ملف المصدر القابل للتعديل",
    "Source_Order": "ترتيب المصدر",
    "Source_Reference": "مرجع المصدر",
    "Source_URL": "رابط المصدر",
    "URL": "الرابط",
    "File_Link": "رابط الملف",
    "Title": "العنوان",
    "Category": "الفئة",
    "Category_Name": "القسم",
    "Content_Text": "نص المحتوى",
    "Publication_Status": "حالة النشر",
    "Audience": "الفئة المستهدفة",
    "Purpose": "الغرض",
    "Usage_Time": "وقت الاستخدام",
    "Domain": "المجال",
    "Channel": "القناة",
    "Entry_Type": "نوع الإدخال",
    # الخدمات
    "Gender_Routing_Rule": "قاعدة التوجيه حسب الجنس",
    "Continuity_Rule": "قاعدة الاستمرارية",
    "Payment_Gateway": "بوابة الدفع",
    "Billing_Policy": "سياسة الفوترة",
    "Effective_Payment_Required_Rule": "قاعدة إلزام الدفع",
    "Effective_Price_Rule": "قاعدة السعر",
    "Activation_Scope": "نطاق التفعيل",
    "Referral_Reason": "سبب الإحالة",
    "Referral_Status": "حالة الإحالة",
    # التوافر والمواعيد
    "Availability_Status": "حالة التوافر",
    "Available_Days": "أيام التوفر",
    "Available_Times": "الأوقات المتاحة",
    "Delivery_Mode": "طريقة التقديم",
    "Slot_Date": "تاريخ الموعد",
    "Slot_Time": "وقت الموعد",
    "Slot_DateTime": "تاريخ ووقت الموعد",
    "Auto_Scheduled": "مجدول تلقائيًا؟",
    "Appointment_Confirmed": "الموعد مؤكد؟",
    # الجلسات
    "Session_Date": "تاريخ الجلسة",
    "Scheduled_Start_At": "وقت البدء المجدول",
    "Actual_Start_At": "وقت البدء الفعلي",
    "Actual_End_At": "وقت الانتهاء الفعلي",
    "Duration_Minutes": "المدة بالدقائق",
    "Session_Status": "حالة الجلسة",
    "Session_Documentation": "توثيق الجلسة",
    "Session_No": "رقم الجلسة في الخطة",
    "Session_Gap_Days": "الفاصل بين الجلسات (أيام)",
    "Delegation_Status": "حالة الإحالة",
    "Delegation_Reason": "سبب الإحالة",
    "Delegated_At": "تاريخ الإحالة",
    "Delegated_By": "أحالها",
    "Next_Delivery_Mode": "طريقة الجلسة التالية",
    "Next_Facility_ID": "منشأة الجلسة التالية",
    "Next_Scheduling_Status": "حالة جدولة الجلسة التالية",
    "Next_Session_Created": "أُنشئت الجلسة التالية؟",
    "Next_Session_Due_Date": "موعد استحقاق الجلسة التالية",
    "Followup_Days": "أيام المتابعة",
    "Followup_Enabled": "المتابعة مفعّلة؟",
    "Followup_Started_At": "تاريخ بدء المتابعة",
    "Followup_Started_By": "بدأ المتابعة",
    "Followup_Status": "حالة المتابعة",
    "Visit_Start_At": "بداية الزيارة",
    "Visit_End_At": "نهاية الزيارة",
    "Visit_Status": "حالة الزيارة",
    "Visit_Summary": "ملخص الزيارة",
    # الخطط
    "Plan_Role": "دور الخطة",
    "Plan_Version": "إصدار الخطة",
    "Plan_Review_Status": "حالة مراجعة الخطة",
    "Plan_PDF_File": "ملف الخطة",
    "Plan_Auto_Action": "الإجراء التلقائي للخطة",
    "Mentor_May_Close_Early": "يحق للمرشد الإغلاق المبكر؟",
    "Mentor_Review_Status": "حالة مراجعة المرشد",
    "Mentor_Decision_Note": "ملاحظة قرار المرشد",
    "Mentor_Can_Edit_Patient_Message": "يحق للمرشد تعديل رسالة المريض؟",
    "Current_Day": "اليوم الحالي",
    "Segment_Start_Day": "يوم بداية المرحلة",
    "Segment_End_Day": "يوم نهاية المرحلة",
    "Sequence_No": "الترتيب",
    "Daily_Message_Locked": "الرسالة اليومية مقفلة؟",
    "Timing": "التوقيت",
    "Trigger": "المحفّز",
    "Send_Status": "حالة الإرسال",
    "Send_To_Patient": "إرسال للمريض؟",
    "Sent_At": "تاريخ الإرسال",
    "Recommended_At": "تاريخ التوصية",
    "Prescription_Title": "عنوان الوصفة",
    # المؤشرات والمقاييس والتقييمات
    "Stage": "المرحلة",
    "Response_1_5": "الإجابة (1-5)",
    "Response_Version": "إصدار الإجابة",
    "Assessment_Date": "تاريخ القياس",
    "Assessment_Status": "حالة القياس",
    "Answer_Method": "طريقة الإجابة",
    "Answer_Number": "الإجابة الرقمية",
    "Answer_Options": "خيارات الإجابة",
    "Answer_Text": "الإجابة النصية",
    "Answer_Type": "نوع الإجابة",
    "Answer_Value": "قيمة الإجابة",
    "Answered_At": "تاريخ الإجابة",
    "Question_Order": "ترتيب السؤال",
    "Question_Text": "نص السؤال",
    "Items_Count": "عدد البنود",
    "Raw_Score": "الدرجة الخام",
    "Adjusted_Score": "الدرجة المعدّلة",
    "Mean_Score": "متوسط الدرجة",
    "Min_Score": "أدنى درجة",
    "Max_Score": "أعلى درجة",
    "Score": "الدرجة",
    "Scoring_Direction": "اتجاه التصحيح",
    "Scoring_Rule": "قاعدة التصحيح",
    "Scoring_Status": "حالة التصحيح",
    "Interpretation": "التفسير",
    "Interpretation_Note": "ملاحظة التفسير",
    "Subscale_Summary": "ملخص المقاييس الفرعية",
    "Calculated_At": "تاريخ الحساب",
    "Consent_Checked": "تم التحقق من الموافقة؟",
    "Consent_Verified": "الموافقة موثّقة؟",
    "Scale_Gate_Passed": "اجتاز شرط المقياس؟",
    "Gate_Checked_At": "تاريخ فحص الشرط",
    "Gate_Failure_Reason": "سبب عدم اجتياز الشرط",
    "Tool_Name": "اسم الأداة",
    "Tool_Type": "نوع الأداة",
    # أعمدة الترحيل 001 وسجل التدقيق
    "Session_Type": "نوع الجلسة",
    "Patient_Consent": "موافقة المريض",
    "Patient_Consent_At": "وقت الموافقة",
    "Baseline_Assessment_ID": "المقياس القبلي",
    "Rejected_At": "تاريخ الرفض",
    "Rejected_By": "رفضه",
    "Rejection_Reason": "سبب الرفض",
    "Audit_ID": "رقم الحدث",
    "Performed_At": "الوقت",
    "Performed_By": "المنفذ",
    "Action": "الإجراء",
    "Entity_Type": "نوع السجل",
    "Entity_ID": "رقم السجل",
    "Old_Status": "الحالة السابقة",
    "New_Status": "الحالة الجديدة",
    "Details": "التفاصيل",
}

# القيم الإنجليزية الشائعة داخل الخلايا
VALUE_LABELS: dict[str, str] = {
    "TRUE": "نعم", "True": "نعم", "true": "نعم", "Yes": "نعم", "yes": "نعم",
    "FALSE": "لا", "False": "لا", "false": "لا", "No": "لا", "no": "لا",
    "Completed": "مكتملة", "completed": "مكتملة",
    "Active": "نشط", "active": "نشط", "Inactive": "غير نشط",
    "Pending": "قيد الانتظار", "pending": "قيد الانتظار",
    "IN Progress": "قيد التنفيذ", "In Progress": "قيد التنفيذ", "in progress": "قيد التنفيذ",
    "Cancelled": "ملغاة", "Canceled": "ملغاة",
    "Approved": "معتمد", "Rejected": "مرفوض", "Draft": "مسودة",
    "Sent": "أُرسلت", "Failed": "فشل الإرسال", "Not Sent": "لم تُرسل",
    "Admin": "مدير النظام", "User": "مقدم خدمة",
    "حى": "على قيد الحياة", "حي": "على قيد الحياة",
    # قواعد الربط
    "RULE-NO-NEED": "لا يوجد احتياج واضح",
    "RULE-IND-01-HIGH": "احتياج واضح في مؤشر واحد",
    "RULE-IND-02-HIGH": "احتياج واضح في مؤشر واحد",
    "RULE-IND-03-LOW": "احتياج واضح في مؤشر واحد",
    "RULE-IND-04-LOW": "احتياج واضح في مؤشر واحد",
    "RULE-DUAL": "احتياجان واضحان",
    "RULE-MULTI": "ثلاثة احتياجات واضحة أو أكثر",
}

INTERNAL_COLUMNS = {"__row_number"}

_STATUS_IND = re.compile(r"^Status (IND-\d{2})$")


_INDICATOR_NAMES: dict[str, str] = {}


def register_indicator_names(definitions: Iterable[dict[str, Any]]) -> None:
    """تسجيل الأسماء الرسمية للمؤشرات من ورقة «تعريف المؤشرات»."""
    for d in definitions or ():
        code = str(d.get("Indicator_Code", "")).strip()
        name = str(d.get("التسمية الرسمية", "")).strip()
        if code and name:
            _INDICATOR_NAMES[code] = name


def indicator_name(code: str, definitions: Iterable[dict[str, Any]] | None = None) -> str:
    code = str(code or "").strip()
    if definitions:
        register_indicator_names(definitions)
    return _INDICATOR_NAMES.get(code) or INDICATOR_FALLBACK_NAMES.get(code, code)


def col(name: str) -> str:
    """ترجمة اسم عمود للعرض."""
    name = str(name)
    if name in COLUMN_LABELS:
        return COLUMN_LABELS[name]
    if name in INDICATOR_FALLBACK_NAMES:
        return f"درجة {indicator_name(name)}"
    m = _STATUS_IND.match(name)
    if m:
        return f"حالة {indicator_name(m.group(1))}"
    return name


def sheet(name: str) -> str:
    return SHEET_LABELS.get(str(name), str(name))


def value(v: Any) -> Any:
    if isinstance(v, bool):
        return "نعم" if v else "لا"
    if isinstance(v, str):
        return VALUE_LABELS.get(v.strip(), v)
    return v


def translate_rows(rows: Iterable[dict[str, Any]], columns: list[str] | None = None,
                   lookups: dict[str, dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """تحويل الصفوف إلى صفوف عرض برؤوس عربية وقيم مترجمة.

    lookups: قاموس لكل عمود يحوّل المعرّف إلى اسم (مثل Patient_ID → اسم المريض).
    """
    lookups = lookups or {}
    out: list[dict[str, Any]] = []
    for r in rows:
        keys = columns or [k for k in r.keys() if k not in INTERNAL_COLUMNS]
        row: dict[str, Any] = {}
        for k in keys:
            v = r.get(k, "")
            if k in lookups and str(v) in lookups[k]:
                v = lookups[k][str(v)]
            label = col(k)
            # تجنب تصادم عمودين يحملان نفس الترجمة
            while label in row:
                label = label + " "
            row[label] = value(v)
        out.append(row)
    return out
