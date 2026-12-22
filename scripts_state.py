"""فحص سريع لحالة الصفوف بعد التنضيف."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store.db as db  # noqa: E402

conn = db.connect(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "incidents.db"))
print("merged:", db.refresh_url_hashes(conn))
for rid in (571, 604, 591, 593, 635):
    row = conn.execute("SELECT id, verify_status, date, killed, substr(verify_note,1,70) n FROM incidents WHERE id=?", (rid,)).fetchone()
    print(rid, tuple(row) if row else "gone")
print("google rows left:", [tuple(x) for x in conn.execute("SELECT id, verify_status FROM incidents WHERE url LIKE '%news.google.com%'")])
print("year:", [tuple(x) for x in conn.execute("SELECT count(*), sum(killed), sum(injured) FROM incidents WHERE date LIKE '2026-%' AND verify_status IN ('verified','corrected')")])
print("status:", [tuple(x) for x in conn.execute("SELECT verify_status, count(*) FROM incidents GROUP BY verify_status")])
