"""طباعة مقاطع من نص المصدر لصفوف محددة (بحث عن التاريخ/الأرقام)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store.db  # noqa: E402
from extract.verify_incident import fetch_text  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = store.db.connect(os.path.join(ROOT, "data", "incidents.db"))

PATTERNS = [r"December", r"Dec\.", r"killed", r"wounded", r"injured", r"two", r"ديسمبر", r"قتل"]

for rid in [int(x) for x in sys.argv[1:]]:
    row = conn.execute("SELECT id, url, title FROM incidents WHERE id=?", (rid,)).fetchone()
    page = fetch_text(row["url"])
    text = page["text"]
    print(f"=== #{rid} http={page['status']} pub={page['published']} chars={len(text)}")
    print("title:", row["title"][:120])
    seen = set()
    for pat in PATTERNS[:5]:
        for m in re.finditer(pat, text):
            start = max(0, m.start() - 120)
            chunk = text[start:m.start() + 140].replace("\n", " ")
            key = chunk[:60]
            if key in seen:
                continue
            seen.add(key)
            print("  ...", chunk)
            if len(seen) > 9:
                break
