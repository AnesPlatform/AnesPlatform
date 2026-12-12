"""تطبيق الترحيل 001 على Google Sheet الحي — يدويًا وبعد المراجعة فقط.

الاستخدام:
    python scripts/apply_migration_001.py            # عرض ما سيتغير فقط
    python scripts/apply_migration_001.py --confirm  # التطبيق الفعلي

يقرأ بيانات حساب الخدمة من .streamlit/secrets.toml.
لا يحذف ولا يعيد تسمية أي عمود؛ يضيف الأعمدة الناقصة في نهاية صف العناوين،
وينشئ ورقة «سجل التدقيق» إن لم تكن موجودة.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

import gspread
from google.oauth2.service_account import Credentials

from config.settings import SPREADSHEET_URL
from database.migrations import MIGRATION_001


def main() -> None:
    confirm = "--confirm" in sys.argv
    secrets = tomllib.loads((ROOT / ".streamlit" / "secrets.toml").read_text(encoding="utf-8"))
    info = dict(secrets["gcp_service_account"])
    info["private_key"] = str(info.get("private_key", "")).replace("\\n", "\n")
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    url = secrets.get("app", {}).get("spreadsheet_url") or SPREADSHEET_URL
    book = gspread.authorize(creds).open_by_url(url)
    titles = {ws.title: ws for ws in book.worksheets()}

    for sheet, cols in MIGRATION_001["add_columns"].items():
        ws = titles.get(sheet)
        if not ws:
            print(f"تخطي: الورقة {sheet} غير موجودة"); continue
        header = ws.row_values(1)
        missing = [c for c, _ in cols if c not in header]
        if not missing:
            print(f"{sheet}: لا شيء مطلوب"); continue
        print(f"{sheet}: سيُضاف {missing} بعد العمود {len(header)}")
        if confirm:
            needed = len(header) + len(missing)
            if ws.col_count < needed:
                ws.add_cols(needed - ws.col_count)
            ws.update_cell(1, len(header) + 1, missing[0]) if len(missing) == 1 else ws.update(
                [missing], gspread.utils.rowcol_to_a1(1, len(header) + 1))

    for sheet, headers in MIGRATION_001["create_sheets"].items():
        if sheet in titles:
            print(f"{sheet}: موجودة"); continue
        print(f"سيتم إنشاء الورقة {sheet} بالأعمدة {headers}")
        if confirm:
            ws = book.add_worksheet(title=sheet, rows=1000, cols=len(headers))
            ws.update([headers], "A1")

    print("تم التطبيق." if confirm else "عرض فقط. أضف --confirm للتطبيق.")


if __name__ == "__main__":
    main()
