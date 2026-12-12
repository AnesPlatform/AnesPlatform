from __future__ import annotations

from typing import Any, Iterable

import streamlit as st

from ui.labels import col, register_indicator_names, translate_rows, value


def label_map(rows: list[dict[str, Any]], key: str, label: str) -> tuple[list[str], dict[str, str]]:
    mapping = {str(r.get(key, "")): str(r.get(label, "") or r.get(key, "")) for r in rows if str(r.get(key, "")).strip()}
    return list(mapping.keys()), mapping


def select_record(label: str, rows: list[dict[str, Any]], key_col: str, label_col: str, *, key: str | None = None,
                  allow_empty: bool = False, format_label=None) -> dict[str, Any] | None:
    """قائمة اختيار تعرض اسمًا عربيًا مفهومًا بدل المعرّف الداخلي.

    format_label: دالة اختيارية تستقبل الصف وتعيد نص العرض.
    """
    if format_label:
        ids = [str(r.get(key_col, "")) for r in rows if str(r.get(key_col, "")).strip()]
        by_id = {str(r.get(key_col, "")): r for r in rows}
        labels = {i: str(format_label(by_id[i])) for i in ids}
    else:
        ids, labels = label_map(rows, key_col, label_col)
    if allow_empty:
        ids = [""] + ids
        labels[""] = "— اختر —"
    if not ids:
        st.info("لا توجد سجلات متاحة")
        return None
    selected = st.selectbox(label, ids, format_func=lambda x: labels.get(x, x), key=key)
    return next((r for r in rows if str(r.get(key_col, "")) == str(selected)), None)


def show_kv(data: dict[str, Any], fields: list[tuple[str, str]], columns: int = 2,
            lookups: dict[str, dict[str, str]] | None = None) -> None:
    lookups = lookups or {}
    cols = st.columns(columns)
    for i, (field, label) in enumerate(fields):
        v = data.get(field, "")
        if field in lookups and str(v) in lookups[field]:
            v = lookups[field][str(v)]
        with cols[i % columns]:
            st.markdown(f"**{label}**")
            shown = value(v)
            if isinstance(shown, float) and shown.is_integer():
                shown = int(shown)
            st.markdown(str(shown) if str(shown).strip() else "—")


_OK = ("مكتمل", "مؤكد", "نشط", "موافق", "مستقر", "حى", "حي")
_WARN = ("بانتظار", "غير محجوزة", "قيد الانتظار", "محالة", "وسطى", "موعد غير مناسب", "IN Progress", "جاهز")
_BAD = ("ملغاة", "مرفوض", "مغلق", "متوفى", "احتياج واضح", "منتهي")
_INFO = ("قيد التنفيذ",)


def badge_class(status: str) -> str:
    s = str(status or "")
    if any(k in s for k in _INFO):
        return "b-info"
    if any(k in s for k in _BAD):
        return "b-bad"
    if any(k in s for k in _WARN):
        return "b-warn"
    if any(k in s for k in _OK):
        return "b-ok"
    return "b-neutral"


def badge_html(status: Any, prefix: str = "") -> str:
    text = value(status) or "—"
    if text == "IN Progress":
        text = "قيد التنفيذ"
    label = f"{prefix}: {text}" if prefix else text
    return f'<span class="anes-badge {badge_class(str(status))}">{label}</span>'


def status_badge(status: str, prefix: str = "") -> None:
    st.markdown(badge_html(status, prefix), unsafe_allow_html=True)


def badges(*items: tuple[str, Any]) -> None:
    st.markdown(" ".join(badge_html(v, p) for p, v in items if str(v or "").strip()), unsafe_allow_html=True)


def hero(title: str, subtitle: str = "", badge_items: list[tuple[str, Any]] | None = None) -> None:
    b = " ".join(badge_html(v, p) for p, v in (badge_items or []) if str(v or "").strip())
    st.markdown(f'<div class="anes-hero"><h2>{title}</h2><div class="anes-muted">{subtitle}</div><div>{b}</div></div>',
                unsafe_allow_html=True)


def selectable_table(rows: list[dict[str, Any]], entity: str, id_col: str, columns: list[str] | None = None,
                     lookups: dict[str, dict[str, str]] | None = None, *, key: str, empty_text: str | None = None,
                     height: int | str = "auto") -> None:
    """جدول قابل للنقر: اختيار صف يفتح صفحة تفاصيل السجل بمعرّفه الحقيقي."""
    from ui.navigation import open_record
    rows = [r for r in rows if str(r.get(id_col, "")).strip()]
    if not rows:
        if empty_text:
            st.info(empty_text)
        return
    display = translate_rows(rows, columns, lookups)
    event = st.dataframe(display, use_container_width=True, hide_index=True, on_select="rerun",
                         selection_mode="single-row", key=f"tbl_{key}", height=height)
    st.caption("اضغط على أي صف لفتح التفاصيل")
    sel = getattr(getattr(event, "selection", None), "rows", None) or []
    if sel:
        idx = sel[0]
        if 0 <= idx < len(rows):
            open_record(entity, rows[idx][id_col])


def related_records_panel(repo, relations: list[tuple], anchor_value: str, lookups: dict[str, dict[str, str]],
                          *, key: str) -> None:
    """لوحة السجلات المرتبطة: كل علاقة بعدد سجلاتها، ويُفتح أي سجل بالنقر."""
    for rel in relations:
        title, entity, sheet, fk, id_col, cols = rel
        try:
            rows = [r for r in repo.rows(sheet) if str(r.get(fk, "")) == str(anchor_value)]
        except Exception:
            rows = []
        with st.expander(f"{title} ({len(rows)})", expanded=False):
            if not rows:
                st.caption("لا توجد سجلات")
            elif entity:
                selectable_table(list(reversed(rows)), entity, id_col, cols, lookups, key=f"{key}_{sheet}")
            else:
                show_table(rows, cols, lookups)


def field_links(row: dict[str, Any], lookups: dict[str, dict[str, str]], *, key: str, columns: int = 3,
                skip: set[str] | None = None, labels: dict[str, str] | None = None) -> None:
    """عرض حقول السجل مرة واحدة؛ المفاتيح الأجنبية تظهر كروابط بالاسم وتفتح السجل المرتبط."""
    from ui.entities import FK_ENTITY
    from ui.navigation import record_link
    skip = (skip or set()) | {"__row_number", "Notes"}
    fields = [(k, v) for k, v in row.items() if k not in skip and str(v if v is not None else "").strip()]
    cols = st.columns(columns)
    for i, (k, v) in enumerate(fields):
        with cols[i % columns]:
            st.markdown(f'<div class="anes-kv-label">{(labels or {}).get(k) or col(k)}</div>', unsafe_allow_html=True)
            shown = lookups.get(k, {}).get(str(v), value(v))
            if isinstance(shown, float) and shown.is_integer():
                shown = int(shown)
            if k in FK_ENTITY:
                record_link(str(shown), FK_ENTITY[k], v, key=f"{key}_{k}_{i}")
            else:
                st.markdown(f'<div class="anes-kv-value">{shown}</div>', unsafe_allow_html=True)


def show_table(rows: Iterable[dict[str, Any]], columns: list[str] | None = None,
               lookups: dict[str, dict[str, str]] | None = None, *, empty_text: str | None = None,
               column_config: dict[str, Any] | None = None) -> None:
    """عرض جدول برؤوس عربية وقيم مترجمة (بديل st.dataframe في كل الصفحات)."""
    rows = list(rows)
    if not rows:
        if empty_text:
            st.info(empty_text)
        return
    display = translate_rows(rows, columns, lookups)
    cfg = {col(k): v for k, v in (column_config or {}).items()}
    st.dataframe(display, use_container_width=True, hide_index=True, column_config=cfg or None)


def show_result(result: dict[str, Any] | list[dict[str, Any]], lookups: dict[str, dict[str, str]] | None = None,
                hide: Iterable[str] = ()) -> None:
    """عرض نتيجة حساب بصيغة عربية مقروءة بدل JSON الخام."""
    items = result if isinstance(result, list) else [result]
    hide = set(hide) | {"__row_number"}
    for item in items:
        fields = [(k, col(k)) for k in item.keys() if k not in hide]
        with st.container(border=True):
            show_kv(item, fields, columns=2, lookups=lookups)


def name_lookups(repo) -> dict[str, dict[str, str]]:
    """قواميس تحويل المعرّفات إلى أسماء مقروءة. القراءة من ذاكرة المستودع المؤقتة."""
    def _safe(sheet: str) -> list[dict[str, Any]]:
        try:
            return repo.rows(sheet)
        except Exception:
            return []

    patients = {str(p.get("Patient_ID")): str(p.get("الاسم") or p.get("Patient_ID")) for p in _safe("Patients")}
    mentors = {str(m.get("Mentor_ID")): str(m.get("Full_Name") or m.get("Mentor_ID")) for m in _safe("Mentors")}
    plans = {str(p.get("Plan_ID")): str(p.get("اسم الخطة") or p.get("Plan_ID")) for p in _safe("الخطط المعتمدة")}
    facilities = {str(f.get("Facility_ID")): str(f.get("اسم العرض") or f.get("اسم الجهة الصحية / المنشأة") or f.get("Facility_ID")) for f in _safe("الجهات الصحية")}
    plan_sessions = {str(s.get("Session_ID")): str(s.get("عنوان الجلسة") or s.get("Session_ID")) for s in _safe("جلسات الخطط")}
    scales = {str(s.get("Special_Scale_Code")): str(s.get("اسم المقياس") or s.get("Special_Scale_Code")) for s in _safe("المقاييس التخصصية")}
    tools = {str(t.get("Tool_ID")): str(t.get("Tool_Name") or t.get("Tool_ID")) for t in _safe("تعريف التقييمات المهنية")}
    prescriptions = {str(r.get("Prescription_ID")): str(r.get("Prescription_Title") or r.get("Prescription_ID")) for r in _safe("وصفات العلاج الشرعي")}
    definitions = _safe("تعريف المؤشرات")
    register_indicator_names(definitions)
    indicators = {str(d.get("Indicator_Code")): str(d.get("التسمية الرسمية") or d.get("Indicator_Code")) for d in definitions}
    services = {str(s.get("Service_ID")): str(s.get("اسم الخدمة") or s.get("Service_ID")) for s in _safe("Services")}
    return {
        "Patient_ID": patients,
        "Mentor_ID": mentors, "Primary_Mentor_ID": mentors, "Original_Mentor_ID": mentors,
        "Delegated_To_Mentor_ID": mentors, "Assigned_Mentor_ID": mentors, "Referring_Mentor_ID": mentors,
        "Plan_ID": plans, "Plan_Code": plans, "Source_Plan_ID": plans,
        "Facility_ID": facilities, "Next_Facility_ID": facilities,
        "Plan_Session_ID": plan_sessions,
        "Special_Scale_Code": scales,
        "Tool_ID": tools,
        "Indicator_Code": indicators,
        "Service_ID": services,
        "Prescription_ID": prescriptions,
        "Provider_ID": mentors,
        "Plan_Assignment_ID": {str(a.get("Assignment_ID")): plans.get(str(a.get("Plan_ID")), str(a.get("Plan_ID"))) for a in _safe("إسناد الخطط")},
        "Slot_ID": {str(x.get("Slot_ID")): f"{x.get('Slot_Date')} — {str(x.get('Slot_Time'))[:5]}" for x in _safe("المواعيد المتاحة")},
        "Created_By": {**mentors}, "Followup_Started_By": mentors, "Death_Recorded_By": mentors, "Delegated_By": mentors,
    }
