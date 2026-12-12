from __future__ import annotations

import streamlit as st

NAVY = "#1B2A4A"
ORANGE = "#F28C28"
SKY = "#EEF7FC"
BORDER = "#DCE8F2"


def apply_theme() -> None:
    st.markdown(
        f"""
        <style>
        html, body, [class*="css"], [data-testid="stAppViewContainer"] {{ direction: rtl; text-align: right; }}
        [data-testid="stSidebar"] {{ direction: rtl; text-align: right; background: {SKY}; }}
        [data-testid="stSidebarNav"] {{ direction: rtl; }}
        h1, h2, h3, h4 {{ color: {NAVY}; }}
        .stButton > button {{ border-radius: 10px; font-weight: 600; }}
        .stButton > button[kind="tertiary"] {{ color: {NAVY}; text-decoration: underline; padding: 0; min-height: 0; }}
        .stAlert {{ direction: rtl; text-align: right; }}
        div[data-testid="stMetric"] {{ direction: rtl; text-align: right; background: {SKY}; border: 1px solid {BORDER};
                                        border-radius: 14px; padding: 12px 16px; }}
        div[data-testid="stMetricValue"] {{ color: {NAVY}; }}
        div[data-testid="stDataFrame"] {{ direction: rtl; }}
        .anes-card {{ border:1px solid {BORDER}; border-radius:14px; padding:16px 18px; background:#fff; margin-bottom:12px; }}
        .anes-hero {{ border-right: 5px solid {ORANGE}; background: {SKY}; border-radius: 14px; padding: 14px 18px; margin-bottom: 14px; }}
        .anes-hero h2 {{ margin: 0 0 6px 0; font-size: 1.5rem; }}
        .anes-muted {{ color:#627D98; font-size:.92rem; }}
        .anes-badge {{ display:inline-block; padding:3px 12px; border-radius:999px; margin:2px 0 2px 6px; font-size:.88rem;
                       font-weight:600; border:1px solid transparent; }}
        .b-neutral {{ background:#F1F5F9; color:#334E68; border-color:#D9E2EC; }}
        .b-ok {{ background:#E3F7EC; color:#146C43; border-color:#B7E4C7; }}
        .b-warn {{ background:#FFF4E5; color:#A85B00; border-color:#FFD8A8; }}
        .b-info {{ background:#E6F4FB; color:#0B5C85; border-color:#B9E1F3; }}
        .b-bad {{ background:#FDECEC; color:#9B1C1C; border-color:#F5C2C2; }}
        .b-navy {{ background:{NAVY}; color:#fff; }}
        .anes-step {{ border:1px solid {BORDER}; border-radius:12px; padding:10px 14px; margin-bottom:8px; background:#fff; }}
        .anes-step.done {{ border-color:#B7E4C7; background:#F4FBF7; }}
        .anes-step.current {{ border-color:{ORANGE}; background:#FFF9F2; }}
        .anes-kv-label {{ color:#627D98; font-size:.85rem; margin-bottom:0; }}
        .anes-kv-value {{ color:{NAVY}; font-weight:600; margin-bottom:10px; }}
        /* إخفاء عناصر Streamlit الإنجليزية الافتراضية (القائمة، زر النشر، مؤشر التشغيل) */
        #MainMenu, [data-testid="stMainMenu"], [data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {{ display: none !important; }}
        </style>
        """,
        unsafe_allow_html=True,
    )
