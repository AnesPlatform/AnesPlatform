from __future__ import annotations

import os
from typing import Any

import streamlit as st

from config.settings import AppSettings, SPREADSHEET_URL, tuple_from_iterable
from core.errors import ConfigurationError
from database.google_sheets import GoogleSheetsRepository
from services.auth_service import AuthService, UserContext
from services.whatsapp_service import WhatsAppService


def get_settings() -> AppSettings:
    app = dict(st.secrets.get("app", {})) if hasattr(st, "secrets") else {}
    return AppSettings(
        spreadsheet_url=str(app.get("spreadsheet_url") or SPREADSHEET_URL),
        admin_emails=tuple_from_iterable(app.get("admin_emails", [])),
        dev_email=str(app.get("dev_email", "")),
        allow_dev_login=bool(app.get("allow_dev_login", False)),
        whatsapp_mode=str(app.get("whatsapp_mode", "webhook")),
        whatsapp_webhook_url=str(app.get("whatsapp_webhook_url", "")),
    )


@st.cache_resource(show_spinner=False)
def get_repo() -> GoogleSheetsRepository:
    settings = get_settings()
    creds = dict(st.secrets.get("gcp_service_account", {}))
    if not creds:
        raise ConfigurationError("بيانات الربط مع جداول جوجل غير مضبوطة في ملف الإعدادات السرية")
    return GoogleSheetsRepository(creds, settings.spreadsheet_url)


@st.cache_resource(show_spinner=False)
def get_whatsapp() -> WhatsAppService:
    settings = get_settings()
    app = dict(st.secrets.get("app", {}))
    meta = dict(st.secrets.get("meta_whatsapp", {}))
    return WhatsAppService(
        mode=settings.whatsapp_mode,
        webhook_url=settings.whatsapp_webhook_url,
        phone_number_id=str(meta.get("phone_number_id", "")),
        access_token=str(meta.get("access_token", "")),
        api_version=str(meta.get("api_version", "v22.0")),
    )


def current_email() -> str:
    settings = get_settings()
    try:
        if getattr(st.user, "is_logged_in", False):
            email = getattr(st.user, "email", "") or ""
            if email:
                return str(email).strip().lower()
    except Exception:
        pass
    if settings.allow_dev_login and settings.dev_email:
        return settings.dev_email.strip().lower()
    return ""


def current_user() -> UserContext:
    email = current_email()
    if not email:
        raise ConfigurationError("المستخدم غير مسجل الدخول")
    return AuthService(get_repo(), get_settings()).resolve(email)
