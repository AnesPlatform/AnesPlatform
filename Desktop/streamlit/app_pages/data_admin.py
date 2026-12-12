from __future__ import annotations

import streamlit as st

from core.context import current_user, get_repo
from core.errors import AnesError
from database.migrations import AUDIT_SHEET, MIGRATION_001
from database.schema_registry import SCHEMAS
from database.schema_validation import validate_repository
from services.audit_service import AuditService
from services.data_integrity_service import data_integrity_report
from services.generic_service import GenericDataService
from ui.components import name_lookups, show_table
from ui.labels import col, sheet as sheet_label
from ui.navigation import set_current_page


def render() -> None:
    set_current_page("data_admin")
    user = current_user()
    if not user.is_admin:
        st.error("هذه الصفحة لمدير النظام فقط"); st.stop()
    repo = get_repo()
    st.title("إدارة البيانات")
    section = st.radio("القسم", ["تقرير سلامة البيانات", "سجل التدقيق", "الترحيلات", "تحديث البيانات من الشيت",
                                 "فحص المخطط", "تعديل سجل"], horizontal=True)
    st.divider()
    if section == "تقرير سلامة البيانات":
        st.caption("التقرير يعرض المشكلات فقط ولا يعدل أو يحذف أي سجل تلقائيًا.")
        if st.button("تشغيل التقرير", type="primary"):
            st.session_state["integrity"] = data_integrity_report(repo)
        issues = st.session_state.get("integrity")
        if issues is not None:
            if not issues:
                st.success("لا توجد مشكلات مكتشفة")
            else:
                counts = {}
                for i in issues:
                    counts[i["الخطورة"]] = counts.get(i["الخطورة"], 0) + 1
                cols = st.columns(len(counts))
                for c, (k, v) in zip(cols, counts.items()):
                    c.metric(k, v)
                st.dataframe([{**i, "الجدول": sheet_label(i["الجدول"])} for i in issues], use_container_width=True, hide_index=True)
    elif section == "سجل التدقيق":
        if not repo.has_sheet(AUDIT_SHEET):
            st.warning("ورقة «سجل التدقيق» غير موجودة؛ الأحداث تُحفظ مؤقتًا في ذاكرة الخادم وتضيع عند إعادة تشغيله. طبّق الترحيل 001.")
        show_table(list(reversed(AuditService(repo).entries()))[:300],
                   ["Performed_At", "Action", "Entity_Type", "Entity_ID", "Patient_ID", "Old_Status", "New_Status", "Performed_By", "Details"],
                   name_lookups(repo),
                   empty_text="لا توجد أحداث")
    elif section == "الترحيلات":
        st.markdown(f"**{MIGRATION_001['title']}** — غير مطبق تلقائيًا. يعمل النظام بدونه (يستخدم حقولًا بديلة موجودة).")
        rows = []
        for sh, cols in MIGRATION_001["add_columns"].items():
            existing = set(repo.columns(sh))
            for c, why in cols:
                rows.append({"الجدول": sheet_label(sh), "العمود": c, "الوصف": why, "الحالة": "موجود" if c in existing else "غير مطبق"})
        rows.append({"الجدول": AUDIT_SHEET, "العمود": "ورقة جديدة", "الوصف": "سجل تدقيق الإجراءات المهمة",
                     "الحالة": "موجود" if repo.has_sheet(AUDIT_SHEET) else "غير مطبق"})
        st.dataframe(rows, use_container_width=True, hide_index=True)
        st.code("python scripts/apply_migration_001.py            # عرض فقط\npython scripts/apply_migration_001.py --confirm  # تطبيق", language="bash")
    elif section == "تحديث البيانات من الشيت":
        st.caption("البيانات تُحفظ في ذاكرة الخادم لتجنب تجاوز حصة Google Sheets. حدّث ورقة بعينها عند تعديلها خارج المنصة.")
        names = list(SCHEMAS.keys()) + ([AUDIT_SHEET] if repo.has_sheet(AUDIT_SHEET) else [])
        chosen = st.multiselect("الأوراق", names, format_func=sheet_label)
        if st.button("تحديث الأوراق المختارة", disabled=not chosen):
            for s in chosen:
                repo.clear_cache(s)
            try:
                repo.prefetch(chosen)
                st.success("تم التحديث بطلب قراءة واحد")
            except Exception as exc:
                st.error(f"تعذر التحديث: {exc}")
    elif section == "فحص المخطط":
        if st.button("تشغيل الفحص"):
            issues = validate_repository(repo)
            levels = {"error": "خطأ", "warning": "تحذير", "info": "معلومة"}
            if issues:
                st.dataframe([{"الجدول": sheet_label(i.get("sheet", "")), "المستوى": levels.get(i.get("level"), i.get("level")),
                               "الملاحظة": i.get("issue")} for i in issues], use_container_width=True, hide_index=True)
            else:
                st.success("لا توجد مشكلات في المخطط")
    else:
        service = GenericDataService(repo)
        sheet = st.selectbox("الجدول", service.sheets(), format_func=sheet_label)
        rows = service.rows(sheet)
        st.caption(f"عدد السجلات: {len(rows)} — التعديل هنا للحالات الاستثنائية؛ الإجراءات التشغيلية تتم من صفحاتها.")
        show_table(rows)
        key = SCHEMAS.get(sheet, {}).get("key")
        if not key or str(key).startswith("(") or "/" in str(key):
            st.info("التعديل العام معطل لهذا الجدول لأن مفتاحه مركب أو غير مؤكد."); return
        values = [str(r.get(key, "")) for r in rows if str(r.get(key, ""))]
        if not values:
            return
        selected = st.selectbox("السجل", values)
        row = next(r for r in rows if str(r.get(key, "")) == selected)
        field = st.selectbox("العمود", [h for h in SCHEMAS[sheet]["logical_headers"] if h != key], format_func=col)
        value = st.text_area("القيمة الجديدة", value=str(row.get(field, "")))
        if st.button("حفظ التعديل", type="primary"):
            try:
                service.update(sheet, selected, {field: value})
                AuditService(repo).log("تعديل يدوي من الإدارة", sheet, selected, user=user, patient_id=row.get("Patient_ID", ""),
                                       old_status=str(row.get(field, ""))[:200], new_status=str(value)[:200], details={"العمود": field})
                st.success("تم التحديث"); st.rerun()
            except AnesError as exc:
                st.error(str(exc))
