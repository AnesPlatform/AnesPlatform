from pathlib import Path
import py_compile

root=Path(__file__).resolve().parents[1]
errors=[]
for p in root.rglob("*.py"):
    if ".venv" in p.parts:
        continue
    try:
        py_compile.compile(str(p),doraise=True)
    except Exception as exc:
        errors.append((p,exc))
if errors:
    for p,e in errors: print(f"FAIL {p}: {e}")
    raise SystemExit(1)
print("All Python files compile successfully")
