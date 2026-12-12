from __future__ import annotations

import streamlit as st

from core.context import get_repo
from services.plan_service import PlanService
from ui.components import field_links, hero, name_lookups, selectable_table, show_table
from ui.navigation import back_button, current_id, set_current_page


def render() -> None:
    set_current_page("plans")
    repo = get_repo(); service = PlanService(repo); lk = name_lookups(repo)
    pid = current_id()
    if not pid:
        st.title("الخطط المعتمدة")
        selectable_table(service.plans(), "plan", "Plan_ID", ["Plan_ID", "اسم الخطة", "Indicator_Code", "عدد الوحدات العلاجية المتاحة",
                                                               "Plan_Review_Status", "Session_Gap_Days"], lk, key="plans_list")
        return
    back_button("plan", "plans")
    plan = repo.get("الخطط المعتمدة", pid)
    if not plan:
        st.error("الخطة غير موجودة"); return
    hero(str(plan.get("اسم الخطة") or pid), f"رمز الخطة: {pid}", [("المراجعة", plan.get("Plan_Review_Status"))])
    field_links({k: plan.get(k, "") for k in ["Indicator_Code", "عدد الوحدات العلاجية المتاحة", "Plan_Version", "Session_Gap_Days",
                                              "Mentor_May_Close_Early", "دواعي الاختيار"]}, lk, key=f"plan_{pid}")
    st.subheader("جلسات الخطة")
    show_table(service.plan_sessions(pid), ["Session_No", "عنوان الجلسة", "الهدف", "المعنى المركزي", "تطبيق المريض", "ضابط الأمان"],
               empty_text="لا توجد جلسات مسجلة لهذه الخطة")
    st.subheader("محتوى الخطة")
    content = [r for r in repo.rows("محتوى الخطط") if str(r.get("Plan_Code")) == pid or str(r.get("Plan_ID")) == pid]
    show_table(content, [k for k in (content[0].keys() if content else []) if k not in {"Plan_Code", "Plan_ID", "__row_number"}],
               empty_text="لا يوجد محتوى مسجل")
