from __future__ import annotations

import streamlit as st

from config.settings import ROLE_UNREGISTERED
from core.context import current_email, current_user, get_repo
from core.errors import ConfigurationError
from ui.theme import apply_theme

st.set_page_config(page_title="أنيس | منصة الدعم الروحي", page_icon="🤝", layout="wide", initial_sidebar_state="expanded")
apply_theme()

# الأوراق الأكثر استخدامًا تُقرأ بطلب واحد مجمّع في أول تفاعل للعملية، ثم تبقى في الذاكرة
COMMON_SHEETS = [
    "Patients", "Mentors", "إسناد المرشد", "سجل جلسات الدعم", "إسناد الخطط", "الخطط المعتمدة", "جلسات الخطط",
    "سجل الإجابات", "نتائج المؤشرات", "الخطط المقترحه", "تعريف المؤشرات", "أسئلة المؤشرات", "إجابات المؤشرات",
    "قواعد الربط", "الجهات الصحية", "المواعيد المتاحة", "المقاييس التخصصية", "طلبات المقاييس التخصصية",
    "تعريف التقييمات المهنية", "تطبيقات التقييم المهني", "توصيات الوصفات", "وصفات العلاج الشرعي", "الزيارات",
]


def _login_gate() -> None:
    if current_email():
        return
    st.title("أنيس | منصة الدعم الروحي")
    st.write("يلزم تسجيل الدخول للمتابعة.")
    if "auth" in st.secrets:
        if st.button("تسجيل الدخول بحساب جوجل", type="primary"):
            st.login("google")
    else:
        st.error("لم يُضبط تسجيل الدخول بحساب جوجل بعد، ووضع الدخول التجريبي غير مفعّل. راجع ملف الإعدادات السرية.")
    st.stop()


_login_gate()

try:
    repo = get_repo()
    if not st.session_state.get("_prefetched"):
        try:
            repo.prefetch(COMMON_SHEETS)
        except Exception:
            pass
        st.session_state["_prefetched"] = True
    user = current_user()
except ConfigurationError as exc:
    st.error(str(exc)); st.stop()

try:
    from ui.labels import register_indicator_names
    register_indicator_names(repo.rows("تعريف المؤشرات"))
except Exception:
    pass

with st.sidebar:
    st.markdown("### أنيس")
    st.caption(user.email)
    st.caption("مدير النظام" if user.is_admin else (user.mentor_name or "مقدم خدمة"))
    try:
        if getattr(st.user, "is_logged_in", False) and st.button("تسجيل الخروج"):
            st.logout()
    except Exception:
        pass

if user.role == ROLE_UNREGISTERED:
    from app_pages.provider_registration import render
    pg = st.navigation([st.Page(render, title="تسجيل مقدم الخدمة", icon=":material/person_add:", url_path="provider-registration")])
elif not user.agreement_ok:
    from app_pages.provider_agreement import render
    pg = st.navigation([st.Page(render, title="اتفاقية مقدم الخدمة", icon=":material/gavel:", url_path="provider-agreement")])
else:
    from app_pages import (
        assessments, availability, dashboard, delegated_sessions, mentors, patients, plan_assignments, plans,
        prescriptions, record, resources, services, sessions, store, transfers, visits,
    )
    from ui.navigation import register_pages

    P = {
        "dashboard": st.Page(dashboard.render, title="لوحة التحكم", icon=":material/dashboard:", url_path="dashboard", default=True),
        "patients": st.Page(patients.render, title="المرضى", icon=":material/badge:", url_path="patients"),
        "visits": st.Page(visits.render, title="الزيارات", icon=":material/visibility:", url_path="visits"),
        "sessions": st.Page(sessions.render, title="الجلسات", icon=":material/event:", url_path="sessions"),
        "delegated": st.Page(delegated_sessions.render, title="الجلسات المحالة", icon=":material/swap_horiz:", url_path="delegated-sessions"),
        "plan_assignments": st.Page(plan_assignments.render, title="الخطط الحالية", icon=":material/assignment:", url_path="current-plans"),
        "plans": st.Page(plans.render, title="الخطط المعتمدة", icon=":material/clinical_notes:", url_path="plans"),
        "assessments": st.Page(assessments.render, title="المقاييس والتقييمات", icon=":material/assessment:", url_path="assessments"),
        "resources": st.Page(resources.render, title="زاد المريض", icon=":material/library_books:", url_path="resources"),
        "prescriptions": st.Page(prescriptions.render, title="وصفات العلاج الشرعي", icon=":material/menu_book:", url_path="prescriptions"),
        "services": st.Page(services.render, title="الخدمات", icon=":material/medical_services:", url_path="services"),
        "store": st.Page(store.render, title="المتجر", icon=":material/storefront:", url_path="store"),
        "mentors": st.Page(mentors.render, title="مقدمو الخدمات", icon=":material/group:", url_path="mentors"),
        "availability": st.Page(availability.render, title="توافر المرشدين", icon=":material/schedule:", url_path="availability"),
        "transfers": st.Page(transfers.render, title="طلبات نقل المرضى", icon=":material/manage_accounts:", url_path="transfers"),
        "record": st.Page(record.render, title="تفاصيل السجل", icon=":material/description:", url_path="record", visibility="hidden"),
    }
    sections = {
        "الرئيسية": [P["dashboard"]],
        "المستفيدون": [P["patients"], P["visits"]],
        "الجلسات": [P["sessions"], P["delegated"]],
        "الخطط والتقييم": [P["plan_assignments"], P["plans"], P["assessments"]],
        "المحتوى": [P["resources"], P["prescriptions"], P["services"], P["store"]],
        "مقدمو الخدمة": [P["mentors"], P["availability"], P["transfers"]],
        "": [P["record"]],
    }
    if user.is_admin:
        from app_pages import data_admin
        P["data_admin"] = st.Page(data_admin.render, title="إدارة البيانات", icon=":material/database:", url_path="data-admin")
        sections["الإدارة"] = [P["data_admin"]]
    # فحص تفرد url_path لمنع تكرار «Two pages resolve to …»
    paths = [p.url_path for p in P.values()]
    assert len(paths) == len(set(paths)), "url_path مكرر في صفحات التنقل"
    register_pages(P)
    pg = st.navigation(sections, expanded=True)
pg.run()
