"""قاعدة البيانات: SQLite بسيطة، ملف واحد بيتحفظ في الريبو (data/incidents.db)."""
from __future__ import annotations

import csv
import json
import os
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    url_hash          TEXT UNIQUE NOT NULL,
    date              TEXT NOT NULL,
    published_at      TEXT,
    country           TEXT,
    country_code      TEXT,
    location          TEXT,
    party             TEXT,
    munition          TEXT,
    munition_inferred INTEGER DEFAULT 0,
    delivery          TEXT,
    killed            INTEGER,
    injured           INTEGER,
    casualties_note   TEXT,
    impact            TEXT,
    link_status       INTEGER,
    link_get          INTEGER,
    title             TEXT,
    description       TEXT,
    source_name       TEXT,
    source_type       TEXT,
    lang              TEXT,
    url               TEXT,
    first_seen        TEXT,
    last_seen         TEXT,
    verify_status     TEXT,
    verify_note       TEXT
);
CREATE INDEX IF NOT EXISTS idx_incidents_date ON incidents(date);
CREATE INDEX IF NOT EXISTS idx_incidents_country ON incidents(country_code);

CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    started_at  TEXT,
    finished_at TEXT,
    raw_articles INTEGER,
    filtered    INTEGER,
    new_incidents INTEGER,
    report_json TEXT
);
"""

COLUMNS = [
    "url_hash", "date", "published_at", "country", "country_code", "location", "party",
    "munition", "munition_inferred", "delivery", "killed", "injured", "casualties_note",
    "impact", "link_status", "link_get", "title", "description", "source_name", "source_type", "lang", "url",
    "first_seen", "last_seen", "verify_status", "verify_note",
]


def _migrate(conn: sqlite3.Connection) -> None:
    """يضيف الأعمدة الجديدة لقاعدة قديمة (CREATE TABLE IF NOT EXISTS مش بيعمل كده)."""
    have = {row[1] for row in conn.execute("PRAGMA table_info(incidents)")}
    for col, ddl in (("verify_status", "TEXT"), ("verify_note", "TEXT"), ("link_get", "INTEGER")):
        if col not in have:
            conn.execute("ALTER TABLE incidents ADD COLUMN %s %s" % (col, ddl))
    conn.commit()


def connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def refresh_url_hashes(conn: sqlite3.Connection) -> int:
    """يظبط الهاش القديم اللي فضل من لينك جوجل قبل التحويل، ويدمج نفس اللينك في صف واحد."""
    from extract.dedupe import url_hash

    rank = {"verified": 0, "corrected": 1, "needs_review": 2, "removed": 3}
    rows = [dict(r) for r in conn.execute(
        "SELECT id, url, url_hash, verify_status FROM incidents").fetchall()]
    groups = {}
    for row in rows:
        groups.setdefault(url_hash(row["url"] or ""), []).append(row)
    removed = 0
    for h, group in groups.items():
        group.sort(key=lambda r: (rank.get(r["verify_status"], 9), r["id"]))
        keep = group[0]
        for other in group[1:]:
            conn.execute("UPDATE incidents SET url_hash=? WHERE id=?",
                         ("%s#dup%d" % (h, other["id"]), other["id"]))
            if other["verify_status"] != "removed":
                conn.execute(
                    "UPDATE incidents SET verify_status='removed', "
                    "verify_note=coalesce(verify_note,'') || ' | ' || ? WHERE id=?",
                    ("مكرر: نفس اللينك متسجل في صف تاني (#%s)" % keep["id"], other["id"]))
                removed += 1
        if keep["url_hash"] != h:
            conn.execute("UPDATE incidents SET url_hash=? WHERE id=?",
                         ("%s#old%d" % (h, keep["id"]), keep["id"]))
            conn.execute("UPDATE incidents SET url_hash=? WHERE id=?", (h, keep["id"]))
    if removed:
        conn.commit()
    return removed


def existing_for_date(conn: sqlite3.Connection, date: str) -> list[dict]:
    rows = conn.execute(
        "SELECT id, url_hash, date, country_code, location, killed, injured, title, verify_status "
        "FROM incidents WHERE date = ?", (date,)
    ).fetchall()
    return [dict(r) for r in rows]


def merge_figures(conn: sqlite3.Connection, row_id: int, killed, injured, note: str) -> None:
    """بيكمّل أرقام صف موجود من صف تاني لنفس الواقعة، وبيسجّل أرقام التاني في النوتة."""
    conn.execute(
        "UPDATE incidents SET killed = COALESCE(killed, ?), injured = COALESCE(injured, ?), "
        "verify_note = COALESCE(verify_note,'') || ' | ' || ? WHERE id = ?",
        (killed, injured, note[:300], row_id),
    )


def insert_incident(conn: sqlite3.Connection, rec: dict) -> None:
    cols = ", ".join(COLUMNS)
    marks = ", ".join("?" for _ in COLUMNS)
    conn.execute(
        f"INSERT OR IGNORE INTO incidents ({cols}) VALUES ({marks})",
        [rec.get(c) for c in COLUMNS],
    )
    conn.commit()


def log_run(conn: sqlite3.Connection, run: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO runs (run_id, started_at, finished_at, raw_articles, filtered, new_incidents, report_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            run["run_id"], run["started_at"], run["finished_at"], run["raw_articles"],
            run["filtered"], run["new_incidents"], json.dumps(run.get("sources", []), ensure_ascii=False),
        ),
    )
    conn.commit()


# source_blocked = المصدر رفض الطلب (403/429/5xx) فما قدرناش نطابق الصفحة،
# لكن البطاقة مطابقة لملخص المصدر — بتتحسب في العدادات ومعلّمة في التقرير
VERIFIED_SQL = "(verify_status IN ('verified','corrected','source_blocked'))"


def _rows(conn: sqlite3.Connection, where: str, params: tuple) -> list[dict]:
    cur = conn.execute(
        "SELECT * FROM incidents WHERE " + where + " AND " + VERIFIED_SQL +
        " ORDER BY date DESC, killed DESC, id DESC", params
    )
    return [dict(r) for r in cur.fetchall()]


def pending_rows(conn: sqlite3.Connection, date: str = "") -> list[dict]:
    """وقائع محتاجة مراجعة (مش داخلة في العدادات)."""
    where = "verify_status = 'needs_review'"
    params: tuple = ()
    if date:
        where += " AND date = ?"
        params = (date,)
    cur = conn.execute(
        "SELECT * FROM incidents WHERE " + where + " ORDER BY date DESC, killed DESC, id DESC", params)
    return [dict(r) for r in cur.fetchall()]


def day_rows(conn: sqlite3.Connection, date: str) -> list[dict]:
    return _rows(conn, "date = ?", (date,))


def year_rows(conn: sqlite3.Connection, year: str) -> list[dict]:
    return _rows(conn, "substr(date,1,4) = ?", (year,))


def month_rows(conn: sqlite3.Connection, month: str) -> list[dict]:
    """وقائع شهر واحد بصيغة YYYY-MM."""
    return _rows(conn, "substr(date,1,7) = ?", (month,))


def available_months(conn: sqlite3.Connection) -> list[dict]:
    cur = conn.execute(
        "SELECT substr(date,1,7) AS month, COUNT(*) AS incidents, "
        "COALESCE(SUM(killed),0) AS killed, COALESCE(SUM(injured),0) AS injured "
        "FROM incidents WHERE " + VERIFIED_SQL + " GROUP BY month ORDER BY month DESC"
    )
    return [dict(r) for r in cur.fetchall()]


def totals(conn: sqlite3.Connection, year: str) -> dict:
    row = conn.execute(
        "SELECT COUNT(*) AS incidents, COALESCE(SUM(killed),0) AS killed, "
        "COALESCE(SUM(injured),0) AS injured, "
        "COUNT(DISTINCT CASE WHEN country_code IS NOT NULL AND country_code <> '' THEN country_code END) AS countries, "
        "COALESCE(SUM(CASE WHEN url IS NOT NULL AND url <> '' THEN 1 ELSE 0 END),0) AS with_source "
        "FROM incidents WHERE substr(date,1,4) = ? AND " + VERIFIED_SQL,
        (year,),
    ).fetchone()
    return dict(row)


def totals_for_day(conn: sqlite3.Connection, date: str) -> dict:
    row = conn.execute(
        "SELECT COUNT(*) AS incidents, COALESCE(SUM(killed),0) AS killed, "
        "COALESCE(SUM(injured),0) AS injured, "
        "COUNT(DISTINCT CASE WHEN country_code IS NOT NULL AND country_code <> '' THEN country_code END) AS countries "
        "FROM incidents WHERE date = ? AND " + VERIFIED_SQL,
        (date,),
    ).fetchone()
    return dict(row)


def verify_counts(conn: sqlite3.Connection, period: str = "") -> dict:
    """عدادات المراجعة: متأكد / متصحح / محتاج مراجعة / متشال. period سنة أو شهر."""
    if len(period) == 7:
        where, params = "substr(date,1,7) = ?", (period,)
    elif len(period) == 4:
        where, params = "substr(date,1,4) = ?", (period,)
    else:
        where, params = "1=1", ()
    cur = conn.execute(
        "SELECT COALESCE(verify_status,'unverified') AS st, COUNT(*) AS n "
        "FROM incidents WHERE " + where + " GROUP BY st", params)
    return {r["st"]: r["n"] for r in cur.fetchall()}


def by_country_for_day(conn: sqlite3.Connection, date: str) -> list[dict]:
    cur = conn.execute(
        "SELECT country, country_code, COUNT(*) AS incidents, "
        "COALESCE(SUM(killed),0) AS killed, COALESCE(SUM(injured),0) AS injured "
        "FROM incidents WHERE date = ? AND " + VERIFIED_SQL +
        " GROUP BY country_code, country ORDER BY incidents DESC",
        (date,),
    )
    return [dict(r) for r in cur.fetchall()]


def by_country(conn: sqlite3.Connection, year: str) -> list[dict]:
    cur = conn.execute(
        "SELECT country, country_code, COUNT(*) AS incidents, "
        "COALESCE(SUM(killed),0) AS killed, COALESCE(SUM(injured),0) AS injured "
        "FROM incidents WHERE substr(date,1,4) = ? AND " + VERIFIED_SQL +
        " GROUP BY country_code, country ORDER BY incidents DESC",
        (year,),
    )
    return [dict(r) for r in cur.fetchall()]


def by_day(conn: sqlite3.Connection, year: str) -> list[dict]:
    cur = conn.execute(
        "SELECT date, COUNT(*) AS incidents, COALESCE(SUM(killed),0) AS killed "
        "FROM incidents WHERE substr(date,1,4) = ? AND " + VERIFIED_SQL +
        " GROUP BY date ORDER BY date",
        (year,),
    )
    return [dict(r) for r in cur.fetchall()]


def by_month(conn: sqlite3.Connection, year: str) -> list[dict]:
    """عداد شهري للسنة: عدد الوقائع والقتلى والمصابين في كل شهر."""
    cur = conn.execute(
        "SELECT substr(date,6,2) AS month, COUNT(*) AS incidents, "
        "COALESCE(SUM(killed),0) AS killed, COALESCE(SUM(injured),0) AS injured "
        "FROM incidents WHERE substr(date,1,4) = ? AND " + VERIFIED_SQL +
        " GROUP BY month ORDER BY month",
        (year,),
    )
    return [dict(r) for r in cur.fetchall()]


def restored_rows(conn: sqlite3.Connection, report_date: str) -> list[dict]:
    """وقائع قديمة (تاريخها أقدم من يوم التقرير) دخلت أو اترجعت النهاردة."""
    cur = conn.execute(
        "SELECT * FROM incidents WHERE date < ? AND substr(first_seen,1,10) = ? AND " + VERIFIED_SQL +
        " ORDER BY date DESC, killed DESC",
        (report_date, report_date),
    )
    return [dict(r) for r in cur.fetchall()]


def export_csv(rows: list[dict], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fields = ["date", "country", "location", "party", "munition", "delivery", "killed", "injured",
              "impact", "link_status", "title", "description", "source_name", "url", "published_at"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def export_json(rows: list[dict], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1, default=str)


def stamp() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
