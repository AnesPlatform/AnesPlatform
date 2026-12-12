"""ترحيلات اختيارية موثقة لورقة Google Sheets.

لا يُطبَّق أي ترحيل تلقائيًا. الكود يعمل بدونها (يستخدم حقولًا بديلة موجودة)،
ويستفيد من الأعمدة الجديدة فور إضافتها. التطبيق يدوي عبر:

    python scripts/apply_migration_001.py --confirm

كل ترحيل يضيف أعمدة في نهاية الورقة فقط (لا يعيد ترتيب ولا يعيد تسمية أي عمود قائم).
"""
from __future__ import annotations

AUDIT_SHEET = "سجل التدقيق"
AUDIT_HEADERS = [
    "Audit_ID", "Performed_At", "Performed_By", "Action", "Entity_Type", "Entity_ID",
    "Patient_ID", "Old_Status", "New_Status", "Details",
]

MIGRATION_001 = {
    "id": "001_workflow_fields",
    "title": "حقول الجلسة الأولى ورفض النقل وسجل التدقيق",
    "add_columns": {
        "سجل جلسات الدعم": [
            ("Session_Type", "نوع الجلسة: «الجلسة الأولى» أو «جلسة خطة». البديل الحالي: وسم داخل Notes."),
            ("Patient_Consent", "موافقة المريض على تقديم الخدمة (نعم/لا). البديل: وسم داخل Notes."),
            ("Patient_Consent_At", "وقت تسجيل الموافقة. البديل: وسم داخل Notes."),
            ("Baseline_Assessment_ID", "رقم المقياس القبلي المرتبط بالجلسة الأولى. البديل: وسم داخل Notes."),
        ],
        "إسناد المرشد": [
            ("Rejected_At", "وقت رفض طلب النقل. البديل: Ended_At + سجل التدقيق."),
            ("Rejected_By", "من رفض طلب النقل. البديل: سجل التدقيق."),
            ("Rejection_Reason", "سبب الرفض الاختياري. البديل: سجل التدقيق."),
        ],
    },
    "create_sheets": {AUDIT_SHEET: AUDIT_HEADERS},
}

MIGRATIONS = [MIGRATION_001]
