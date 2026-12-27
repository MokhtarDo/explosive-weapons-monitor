"""بيعيد تصنيف الصفوف اللي اتوقفت لأن صفحة المصدر رفضت الطلب (403/429/5xx).

القاعدة: الصف ده مش «مش متحقق»، ده «مش مقروء». بنفحص البطاقة على ملخص المصدر
اللي عندنا ونعلّمه source_blocked (وبيتحسب في العدادات) بدل needs_review.
التشغيل: python3 scripts_reclass_blocked.py [--apply]
"""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from extract.verify_incident import _verify_from_snippet  # noqa: E402

APPLY = "--apply" in sys.argv
BLOCKED = (0, 401, 403, 405, 429)
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))
conn.row_factory = sqlite3.Row


def blocked_code(row) -> int:
    for key in ("link_get", "link_status"):
        try:
            code = int(row[key] or 0)
        except (TypeError, ValueError):
            continue
        if code in BLOCKED or code >= 500:
            return code
    return 0


def totals():
    r = conn.execute(
        "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
        "count(distinct case when country_code<>'' then country_code end) FROM incidents "
        "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
    ).fetchone()
    return tuple(r)


before = totals()
rows = conn.execute(
    "SELECT id, date, title, description, killed, injured, verify_note, link_status, link_get, "
    "country, location FROM incidents WHERE verify_status='needs_review' ORDER BY date, id"
).fetchall()

changed, kept, by_day = [], [], {}
for row in rows:
    code = blocked_code(row)
    note = (row["verify_note"] or "")
    if not code or not note.startswith("المصدر مش رادّ"):
        continue
    rec = {"title": row["title"], "description": row["description"],
           "killed": row["killed"], "injured": row["injured"]}
    out = _verify_from_snippet(rec, code)
    if out["status"] != "source_blocked":
        kept.append((row["id"], out["status"], "; ".join(out["issues"])[:120]))
        continue
    changed.append((row["id"], row["date"], row["country"], row["location"],
                    row["killed"], row["injured"]))
    by_day[row["date"]] = by_day.get(row["date"], 0) + 1
    if APPLY:
        corr = out.get("corrections") or {}
        conn.execute(
            "UPDATE incidents SET verify_status='source_blocked', verify_note=?, "
            "killed=COALESCE(?, killed), injured=COALESCE(?, injured) WHERE id=?",
            ("; ".join(out["issues"])[:400], corr.get("killed"), corr.get("injured"), row["id"]),
        )

if APPLY:
    conn.commit()

print(f"صفوف اتحولت لـsource_blocked: {len(changed)}  (apply={APPLY})")
print("باليوم:", dict(sorted(by_day.items())))
print("فضلت needs_review رغم الحجب (مش مطابقة للملخص):", len(kept))
for k in kept[:12]:
    print("  ", k)
print("السنة قبل:", before)
if APPLY:
    print("السنة بعد:", totals())
