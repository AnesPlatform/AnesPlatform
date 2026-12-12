from __future__ import annotations

import streamlit as st

from core.context import get_repo
from core.utils import truthy


def render() -> None:
    repo=get_repo(); st.title("زاد المريض")
    rows=[r for r in repo.rows("زاد المريض") if truthy(r.get("Is_Active")) and str(r.get("Publication_Status","")) not in {"موقوف","غير منشور"}]
    categories=sorted({str(r.get("Category_Name","")) for r in rows if str(r.get("Category_Name",""))})
    category=st.selectbox("القسم",["الكل"]+categories)
    q=st.text_input("بحث")
    filtered=rows
    if category!="الكل": filtered=[r for r in filtered if str(r.get("Category_Name"))==category]
    if q: filtered=[r for r in filtered if q in str(r.get("Title","")) or q in str(r.get("Content_Text",""))]
    for r in filtered[:100]:
        with st.expander(str(r.get("Title") or r.get("Content_ID"))):
            st.write(r.get("Content_Text",""))
            st.caption(f"القسم: {r.get('Category_Name','')} | الإصدار: {r.get('Version','')}")
