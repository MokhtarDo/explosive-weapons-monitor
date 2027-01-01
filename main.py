#!/usr/bin/env python3
"""الدورة الكاملة: سحب → فلترة → استخراج → دمج مكرر → تخزين → تقارير → إشعار.

التشغيل:
    python main.py                  # دورة اليوم (توقيت القاهرة) + كل المخرجات
    python main.py --date 2026-12-17 --no-notify
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import yaml

from collectors import gdelt, googlenews, reliefweb, rss, social, telegram
from collectors.base import HttpClient
from extract.dedupe import find_duplicate, url_hash
from extract.fields import Extractor, description, iso_date
from extract.filters import Filters
from extract.links import resolve_many
from extract.normalize import normalize
from extract.verify import check_links
from extract.impact_quote import impact_quote
from extract.verify_incident import verify_many
from report import docx_cards, docx_report, html_report, telegram_notify, xlsx_report
from store import db as store

ROOT = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("monitor")


def load_yaml(rel_path: str) -> dict:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def local_tz(name: str):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # احتياطي لو مفيش بيانات مناطق زمنية
        return timezone(timedelta(hours=2))


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def collect_all(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    """بيشغّل كل المصادر، ولو مصدر وقع التطبيق بيكمّل."""
    articles: list[dict] = []
    reports: list[dict] = []
    jobs = [
        ("rss", lambda: rss.collect(client, cfg)),
        ("gdelt", lambda: gdelt.collect(client, cfg)),
        ("google_news", lambda: googlenews.collect(client, cfg)),
        ("telegram", lambda: telegram.collect(client, cfg)),
        ("reliefweb", lambda: reliefweb.collect(client, cfg)),
        ("reddit", lambda: social.collect_reddit(client, cfg)),
        ("bluesky", lambda: social.collect_bluesky(client, cfg)),
    ]
    for name, job in jobs:
        try:
            arts, rep = job()
            articles.extend(arts)
            reports.extend(rep)
            log.info("مصدر %s: %s خبر", name, len(arts))
        except Exception as exc:  # أي مصدر يفشل مش يوقف الدورة
            log.exception("مصدر %s وقع: %s", name, exc)
            reports.append({"source": name, "type": name, "status": f"خطأ: {exc}", "count": 0})
    return articles, reports


def build_records(articles: list[dict], filters: Filters, extractor: Extractor,
                  cfg: dict, tz) -> tuple[list[dict], dict]:
    """فلترة + استخراج حقول. بيرجع (سجلات مقبولة, إحصاءات الفلترة)."""
    accepted: list[dict] = []
    stats = {"total": len(articles), "no_weapon": 0, "no_impact": 0, "short": 0, "excluded": 0, "no_url": 0}
    seen_urls: set[str] = set()

    for art in articles:
        url = (art.get("url") or "").strip()
        if not url or not url.startswith("http"):
            stats["no_url"] += 1
            continue
        uh = url_hash(url)
        if uh in seen_urls:
            continue
        seen_urls.add(uh)

        check = filters.check(art["title"], art.get("summary", ""))
        if not check["ok"]:
            reason = check["reason"]
            if "سلاح" in reason:
                stats["no_weapon"] += 1
            elif "أثر" in reason:
                stats["no_impact"] += 1
            elif "قصير" in reason:
                stats["short"] += 1
            else:
                stats["excluded"] += 1
            continue

        text = normalize(f"{art['title']} {art.get('summary', '')}")
        country, code = extractor.country(text, art.get("country_hint", ""), normalize(art["title"]))
        munition, inferred = extractor.munition(text)
        killed, injured, note = extractor.casualties(text)
        published = art.get("published")
        try:
            pub_dt = datetime.fromisoformat(published) if published else datetime.now(timezone.utc)
        except ValueError:
            pub_dt = datetime.now(timezone.utc)
        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=timezone.utc)

        accepted.append(
            {
                "url_hash": uh,
                "date": iso_date(pub_dt.astimezone(tz)),
                "published_at": pub_dt.astimezone(timezone.utc).isoformat(),
                "country": country or "غير محدد",
                "country_code": code,
                "location": extractor.place(text, code),
                "party": extractor.party(text),
                "munition": munition,
                "munition_inferred": 1 if inferred else 0,
                "delivery": extractor.delivery_method(text),
                "killed": killed,
                "injured": injured,
                "casualties_note": note,
                "impact": impact_quote(f"{art['title']} {art.get('summary', '')}") or "المصدر مذكرش",
                "title": art["title"],
                "description": description(art["title"], art.get("summary", "")),
                "source_name": art.get("source_name", ""),
                "source_type": art.get("source_type", ""),
                "lang": art.get("lang", ""),
                "url": url,
                "first_seen": store.stamp(),
                "last_seen": store.stamp(),
            }
        )
    # تحويل لينكات أخبار جوجل الوسيطة للينك المقال الأصلي عند الناشر
    if accepted:
        google_total = len([r for r in accepted if "news.google.com" in r["url"]])
        resolved = resolve_many([r["url"] for r in accepted])
        fixed = 0
        for rec in accepted:
            new_url = resolved.get(rec["url"])
            if new_url and new_url != rec["url"]:
                rec["url"] = new_url
                rec["url_hash"] = url_hash(new_url)
                rec["source_type"] = f"{rec['source_type']}|resolved"
                fixed += 1
        stats["google_links_total"] = google_total
        stats["google_links_resolved"] = fixed
        log.info("لينكات جوجل: %s اتحوّلت من %s", fixed, google_total)
    return accepted, stats


def _merge_figures_into(conn, keep: dict, dup: dict) -> None:
    """لو الصف المحفوظ ناقص أرقام والصف المكرر فيه أرقام أكتر: نكمّل المحفوظ
    ونسجّل أرقام التاني في النوتة (نفس اليوم + نفس المكان = نفس الواقعة)."""
    if not keep.get("id"):
        return
    have = [keep.get("killed"), keep.get("injured")]
    other = [dup.get("killed"), dup.get("injured")]
    fill = [o if h is None else h for h, o in zip(have, other)]
    gained = [(h, o) for h, o in zip(have, other) if h is None and o is not None]
    if not gained:
        return
    note = "دمج أرقام من مصدر تاني لنفس الواقعة: " + "، ".join(
        f"{'قتلى' if i == 0 else 'مصابين'} {o}" for i, (h, o) in enumerate(gained))
    store.merge_figures(conn, keep["id"], fill[0], fill[1], note)
    keep["killed"], keep["injured"] = fill[0], fill[1]


def dedupe(records: list[dict], conn) -> tuple[list[dict], int]:
    """بيشيل المكرر جوه الدورة وجوه قاعدة البيانات."""
    fresh: list[dict] = []
    dup_count = 0
    buckets: dict[str, list[dict]] = {}

    def bucket_for(date: str) -> list[dict]:
        if date not in buckets:
            buckets[date] = store.existing_for_date(conn, date)
        return buckets[date]

    # نفس اللينك في أي يوم = مكرر (الواقعة ممكن ترجع بتاريخ تاني)
    seen_db_urls = {url_hash(row[0]) for row in conn.execute("SELECT url FROM incidents")}
    for rec in records:
        rh = url_hash(rec.get("url", ""))
        if rh in seen_db_urls:
            dup_count += 1
            continue
        bucket = bucket_for(rec["date"])
        dup = find_duplicate(rec, bucket)
        if dup is not None:
            dup_count += 1
            _merge_figures_into(conn, dup, rec)
            continue
        seen_db_urls.add(rh)
        bucket.append(rec)
        fresh.append(rec)
    return fresh, dup_count


def _in_delivery_window(now=None, noon: bool = False) -> bool:
    """هل إحنا جوه نافذة التسليم بتوقيت القاهرة؟

    النافذة الأساسية 19:45–20:30، ولو noon_send مفعّل بتضاف نافذة الضهر 12:00–12:30.
    مستقل عن التوقيت الصيفي لأن Cairo zone بتتعامل معاه.
    """
    from zoneinfo import ZoneInfo
    now = now or datetime.now(ZoneInfo("Africa/Cairo"))
    minutes = now.hour * 60 + now.minute
    windows = [(19 * 60 + 45, 20 * 60 + 30)]
    if noon:
        windows.append((12 * 60, 12 * 60 + 30))
    return any(start <= minutes <= end for start, end in windows)


def summarize_totals(day_rows: list[dict], year_rows: list[dict]) -> dict:
    """Summarize the same verified, de-duplicated rows used by the reports and page."""
    verified = [r for r in year_rows if r.get("verify_status") in ("verified", "corrected", "source_blocked")]
    verified_day = [r for r in day_rows if r.get("verify_status") in ("verified", "corrected", "source_blocked")]
    return {
        "day_incidents": len(verified_day),
        "day_killed": sum(r.get("killed") or 0 for r in verified_day),
        "day_injured": sum(r.get("injured") or 0 for r in verified_day),
        "day_countries": len({r.get("country_code") for r in verified_day if r.get("country_code")}),
        "year_incidents": len(verified),
        "year_killed": sum(r.get("killed") or 0 for r in verified),
        "year_injured": sum(r.get("injured") or 0 for r in verified),
        "year_countries": len({r.get("country_code") for r in verified if r.get("country_code")}),
        "with_source": sum(bool(r.get("url")) for r in verified),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="مرصد الأسلحة المتفجرة — دورة يومية")
    ap.add_argument("--config", default="config/config.yml")
    ap.add_argument("--date", default="", help="تاريخ التقرير YYYY-MM-DD (افتراضي: النهاردة بتوقيت القاهرة)")
    ap.add_argument("--no-notify", action="store_true", help="متبعتش إشعار تليجرام")
    ap.add_argument("--reports-only", action="store_true",
                    help="من غير سحب: أعد بناء التقارير والصفحة من قاعدة البيانات الموجودة")
    ap.add_argument("--pages-url", default=os.environ.get("PAGES_URL", ""), help="رابط GitHub Pages للينكات")
    ap.add_argument("--skip-page", action="store_true",
                    help="ما تلمسش صفحات الموقع (لإعادة إرسال تقرير يوم قديم)")
    ap.add_argument("--force-send", action="store_true",
                    help="ابعت حتى لو اتسجل إن النهاردة اتبعت قبل كده")
    ap.add_argument("--pdf", action="store_true",
                    help="ابعت تقارير الورد PDF في الدورة دي")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    setup_logging(args.verbose)
    cfg = load_yaml(args.config)
    cfg["sources_rss"] = load_yaml("config/sources.yml").get("rss", [])
    src = load_yaml("config/sources.yml")
    cfg["sources_gdelt"] = src.get("gdelt", {})
    cfg["sources_googlenews"] = src.get("google_news", {})
    cfg["sources_telegram"] = src.get("telegram", {})
    cfg["sources_reliefweb"] = src.get("reliefweb", {})
    cfg["sources_reddit"] = src.get("reddit", {})
    cfg["sources_bluesky"] = src.get("bluesky", {})
    keywords = load_yaml("config/keywords.yml")
    gazetteer = load_yaml("config/gazetteer.yml")

    tz = local_tz(cfg.get("timezone", "Africa/Cairo"))
    now_local = datetime.now(tz)
    report_date = args.date or iso_date(now_local)
    run_id = f"{report_date}-{uuid.uuid4().hex[:8]}"
    started = store.stamp()

    paths = cfg.get("paths", {})
    data_dir = os.path.join(ROOT, paths.get("data_dir", "data"))
    reports_dir = os.path.join(ROOT, paths.get("reports_dir", "reports"))
    site_dir = os.path.join(ROOT, paths.get("site_dir", "docs"))
    if args.skip_page:
        import tempfile
        site_dir = tempfile.mkdtemp(prefix="skip-page-")
        log.info("--skip-page: صفحات الموقع مش هتتغير (بتبني في مجلد مؤقت)")
    db_path = os.path.join(data_dir, "incidents.db")

    conn = store.connect(db_path)
    repaired = store.refresh_url_hashes(conn)
    if repaired:
        log.info("تنضيف مكرر اللينك: %s صف", repaired)
    if args.reports_only:
        log.info("إعادة بناء التقارير فقط من قاعدة البيانات (%s)", report_date)
        articles, source_reports, records = [], [], []
        stats = {"total": 0, "no_weapon": 0, "no_impact": 0, "short": 0, "excluded": 0, "no_url": 0}
        fresh, dup_count, link_check = [], 0, {"checked": 0, "ok": 0, "failed": 0}
    else:
        log.info("بدء دورة %s (توقيت %s)", report_date, cfg.get("timezone"))
        client = HttpClient(cfg)
        articles, source_reports = collect_all(client, cfg)
        log.info("إجمالي الأخبار المسحوبة: %s", len(articles))

        filters = Filters(keywords, cfg)
        extractor = Extractor(keywords, gazetteer)
        records, stats = build_records(articles, filters, extractor, cfg, tz)
        log.info("عدّت الفلترة: %s من %s", len(records), stats["total"])

        fresh, dup_count = dedupe(records, conn)
        # محاولة تانية لتحويل لينكات جوجل اللي ما اتحولتش — والمش متحوّل ما يتسجلش كصف خالص
        still_google = [r for r in fresh if "news.google.com" in (r.get("url") or "")]
        if still_google:
            retry = resolve_many([r["url"] for r in still_google])
            kept_after_retry = []
            for rec0 in fresh:
                if "news.google.com" in (rec0.get("url") or ""):
                    target = retry.get(rec0["url"])
                    if not target:
                        stats["google_unresolved_dropped"] = stats.get("google_unresolved_dropped", 0) + 1
                        continue
                    rec0["url"] = target
                    rec0["url_hash"] = url_hash(target)
                kept_after_retry.append(rec0)
            fresh = kept_after_retry
            log.info("لينكات جوجل بعد المحاولة التانية: %s اتحوّلت، %s اتشالت",
                     len(retry), stats.get("google_unresolved_dropped", 0))
        link_check = check_links(fresh) if fresh else {"checked": 0, "ok": 0, "failed": 0,
                                                       "blocked": 0, "dead": 0, "unreachable": 0}
        # مراجعة كل واقعة جديدة على نص مصدرها قبل الحفظ
        if fresh:
            gaz_map = {c["code"]: c for c in gazetteer.get("countries", [])}
            vres = verify_many(fresh, gaz_map)
            kept = []
            vcount = {"verified": 0, "corrected": 0, "source_blocked": 0, "needs_review": 0, "removed": 0}
            date_changes = []
            for rec, res in zip(fresh, vres):
                rec["verify_status"] = res["status"]
                rec["verify_note"] = "; ".join(res["issues"])[:400]
                if res.get("http") is not None:
                    rec["link_get"] = res["http"]
                for key, val in res["corrections"].items():
                    if key == "date":
                        date_changes.append({"url": rec.get("url", ""), "from": rec.get("date"),
                                             "to": val, "evidence": "; ".join(res["issues"])[:300]})
                    rec[key] = val
                vcount[res["status"]] = vcount.get(res["status"], 0) + 1
                if res["status"] != "removed":
                    kept.append(rec)
            fresh = kept
            stats["verify"] = vcount
            stats["date_changes"] = date_changes
            log.info("مراجعة المصادر: %s", vcount)
        for rec in fresh:
            store.insert_incident(conn, rec)
        log.info("وقائع جديدة: %s (مكرر متشال: %s)", len(fresh), dup_count)

    # ---------- المخرجات ----------
    day_rows = store.day_rows(conn, report_date)
    # عدّاد لينكات جوجل الوسيطة: كل صف معروض (مش الجديد بس)
    link_check["google_intermediates"] = len(
        [r for r in day_rows if "news.google.com" in (r.get("url") or "")])
    year_rows = store.year_rows(conn, report_date[:4])
    by_country_day = store.by_country_for_day(conn, report_date)
    by_country_year = store.by_country(conn, report_date[:4])
    # «غير محدد» مش دولة: بيتشال من عداد الدول وبيتذكر في سطر منفصل
    unknown_country_rows = [c for c in by_country_year
                            if not (c.get("country_code") or "").strip()
                            or c.get("country") in ("غير محدد", "")]
    by_country_year = [c for c in by_country_year if c not in unknown_country_rows]
    by_month_year = store.by_month(conn, report_date[:4])
    totals = summarize_totals(day_rows, year_rows)

    # نوتات على مستوى اليوم (حصائل غير مقسمة مثلًا) — state/day_notes.json
    day_notes: list[str] = []
    try:
        with open(os.path.join(ROOT, "state", "day_notes.json"), encoding="utf-8") as _fh:
            day_notes = list((json.load(_fh) or {}).get(report_date, []))
    except (OSError, ValueError):
        day_notes = []

    docx_path = os.path.join(reports_dir, f"report-{report_date}.docx")
    xlsx_path = os.path.join(reports_dir, f"report-{report_date}.xlsx")
    docx_report.build(report_date, day_rows, totals, by_country_day or by_country_year,
                      source_reports, cfg, docx_path, day_notes=day_notes)
    try:
        xlsx_report.build(report_date, day_rows, year_rows, totals, by_country_year, xlsx_path)
        log.info("ملف الإكسل: %s", os.path.relpath(xlsx_path, ROOT))
    except Exception as exc:  # noqa: BLE001 — الإكسل مايوقفش التقرير
        log.warning("فشل بناء ملف الإكسل: %s", exc)

    # ملفين ورد بالبطاقات الكاملة — **تراكمي**: كل وقائع السنة لحد يوم التقرير
    from bot.commands import ARAB_STATES
    year_all_rows = year_rows                      # كل وقائع السنة لحد النهاردة
    arab_year_rows = [r for r in year_all_rows if r.get("country_code") in ARAB_STATES]
    arab_year_by_country = [c for c in by_country_year if c.get("country_code") in ARAB_STATES]
    arab_day_rows = [r for r in day_rows if r.get("country_code") in ARAB_STATES]
    restored_rows = store.restored_rows(conn, report_date)
    verify_counts = store.verify_counts(conn, report_date[:4])
    pending_rows = store.pending_rows(conn)

    def _totals_for(rows: list[dict], day_subset: list[dict] | None = None) -> dict:
        d = day_rows if day_subset is None else day_subset
        return summarize_totals(d, rows)

    cards_world_path = os.path.join(reports_dir, f"cards-world-{report_date}-cumulative.docx")
    cards_arab_path = os.path.join(reports_dir, f"cards-arab-{report_date}-cumulative.docx")
    docx_report.build(
        report_date, year_all_rows, _totals_for(year_all_rows), by_country_year, [], cfg,
        cards_world_path, scope_ar="لكل دول العالم",
        restored=restored_rows, verify_counts=verify_counts, pending=pending_rows,
        day_notes=day_notes,
        title_ar=f"رصد الأسلحة المتفجرة — تقرير تراكمي لكل دول العالم (1 يناير {report_date[:4]} — {report_date})",
    )
    docx_report.build(
        report_date, arab_year_rows, _totals_for(arab_year_rows, arab_day_rows), arab_year_by_country, [], cfg,
        cards_arab_path, scope_ar="للدول العربية",
        restored=[r for r in restored_rows if r.get("country_code") in ARAB_STATES],
        verify_counts=verify_counts,
        pending=[r for r in pending_rows if r.get("country_code") in ARAB_STATES],
        day_notes=[n for n in day_notes if "غزة" in n or "العربية" in n] or None,
        title_ar=f"رصد الأسلحة المتفجرة — تقرير تراكمي للدول العربية الـ٢٢ (1 يناير {report_date[:4]} — {report_date})",
    )

    # نسخ الملفات لمجلد الصفحة عشان تتحمّل من GitHub Pages
    site_reports = os.path.join(site_dir, "reports")
    os.makedirs(site_reports, exist_ok=True)
    import shutil
    for src_path in (docx_path, xlsx_path, cards_world_path, cards_arab_path):
        if os.path.exists(src_path):
            shutil.copy2(src_path, os.path.join(site_reports, os.path.basename(src_path)))
        else:
            log.warning("ملف مش موجود للنشر على الصفحة: %s", src_path)

    csv_day = os.path.join(data_dir, "daily", f"{report_date}.csv")
    json_day = os.path.join(data_dir, "daily", f"{report_date}.json")
    csv_year = os.path.join(data_dir, "yearly", f"{report_date[:4]}.csv")
    store.export_csv(day_rows, csv_day)
    store.export_json(day_rows, json_day)
    store.export_csv(year_rows, csv_year)
    html_report.write_year_json(year_rows, os.path.join(site_dir, "data", f"{report_date[:4]}.json"))

    # صفحات الأيام
    days_dir = os.path.join(site_dir, "days")
    os.makedirs(days_dir, exist_ok=True)
    day_list = []
    for d in store.by_day(conn, report_date[:4]):
        href = f"days/{d['date']}.html"
        day_list.append({"date": d["date"], "incidents": d["incidents"], "href": href})
        # كل يوم ليه صفحة، حتى يوم التقرير نفسه (مراسي #iN بتستخدمها رسائل تليجرام)
        rows_for_day = store.day_rows(conn, d["date"])
        html_report.build(
            d["date"], rows_for_day, [], totals, by_country_year, [], cfg,
            os.path.join(days_dir, f"{d['date']}.html"),
            files={"docx": f"../reports/report-{d['date']}.docx",
                   "xlsx": f"../reports/report-{d['date']}.xlsx"},
        )

    # تنظيف صفحات أيام قديمة مبقاش فيها وقائع محسوبة
    keep = {d["date"] + ".html" for d in day_list}
    for old in os.listdir(days_dir):
        if old.endswith(".html") and old not in keep:
            os.remove(os.path.join(days_dir, old))
            log.info("اتشالت صفحة يوم قديمة: %s", old)

    # صفحات الشهور
    months_dir = os.path.join(site_dir, "months")
    os.makedirs(months_dir, exist_ok=True)
    from bot.commands import month_label
    month_list = []
    for m in store.available_months(conn):
        rows_for_month = store.month_rows(conn, m["month"])
        counts: dict[str, int] = {}
        for r in rows_for_month:
            key = r.get("country") or "غير محدد"
            counts[key] = counts.get(key, 0) + 1
        month_by_country = [{"country": k, "incidents": v}
                            for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)]
        month_totals = {
            "day_incidents": len(rows_for_month),
            "day_killed": sum(r.get("killed") or 0 for r in rows_for_month),
            "day_injured": sum(r.get("injured") or 0 for r in rows_for_month),
            "day_countries": len(counts),
            "year_incidents": totals.get("year_incidents", 0),
            "year_killed": totals.get("year_killed", 0),
            "year_countries": totals.get("year_countries", 0),
        }
        html_report.build(
            m["month"], rows_for_month, [], month_totals, month_by_country, [], cfg,
            os.path.join(months_dir, f"{m['month']}.html"),
            period_label=f"شهر {month_label(m['month'])}",
        )
        month_list.append({"month": m["month"], "label": month_label(m["month"]),
                           "incidents": m["incidents"], "href": f"months/{m['month']}.html"})

    base = args.pages_url.rstrip("/")
    links = {
        "page": f"{base}/" if base else "",
        "docx": f"{base}/reports/report-{report_date}.docx" if base else "",
        "xlsx": f"{base}/reports/report-{report_date}.xlsx" if base else "",
        "csv": f"{base}/data/{report_date[:4]}.json" if base else "",
    }
    # ---------- التقرير الشهري (من يوم 28 في الشهر) ----------
    monthly_notice = ""
    if int(report_date[8:10]) >= 28:
        month = report_date[:7]
        mrows = store.month_rows(conn, month)
        # بداية التغطية الفعلية للشهر (مثلًا ديسمبر 2026 = من 19، يوم بدء الرصد)
        mfrom = ((cfg.get("report") or {}).get("month_start_overrides") or {}).get(month, "")
        if mfrom:
            mrows = [r for r in mrows if (r.get("date") or "") >= mfrom]
        marab = [r for r in mrows if r.get("country_code") in ARAB_STATES]
        mcounts = store.verify_counts(conn, month)
        for tag, sub, mtitle, mscope in (
            ("world", mrows, f"تقرير شهري — العالم — شهر {month}" + (f" (من {mfrom})" if mfrom else ""), ""),
            ("arab", marab, f"تقرير شهري — الدول العربية الـ٢٢ — شهر {month}" + (f" (من {mfrom})" if mfrom else ""),
             "للدول العربية"),
        ):
            mpath = os.path.join(reports_dir, f"monthly-{tag}-{month}.docx")
            docx_report.build(month, sub, _totals_for(sub, sub), by_country_year, [], cfg, mpath,
                              title_ar=mtitle, scope_ar=mscope, verify_counts=mcounts,
                              period_word="الشهر", period_title=f"تقرير شهر {month}")
            site_m = os.path.join(site_dir, "reports", os.path.basename(mpath))
            os.makedirs(os.path.dirname(site_m), exist_ok=True)
            import shutil as _sh
            _sh.copy2(mpath, site_m)
        monthly_notice = (f"التقرير الشهري لشهر {month}" + (f" (من {mfrom})" if mfrom else "") +
                          f" جاهز — عالم: {len(mrows)} واقعة، عربي: {len(marab)} واقعة.")
        log.info(monthly_notice)

    _mfrom = ((cfg.get("report") or {}).get("month_start_overrides") or {}).get(report_date[:7], "")
    months_note = ""
    if _mfrom:
        _all_month = store.month_rows(conn, report_date[:7])
        _scoped = [r for r in _all_month if (r.get("date") or "") >= _mfrom]
        months_note = (f"التقرير الشهري لشهر {report_date[:7]} يغطي من {_mfrom} ({len(_scoped)} واقعة)؛ "
                       f"باقي وقائع الشهر ({len(_all_month) - len(_scoped)}) قبل بداية التغطية وداخلة في عداد السنة.")
    html_report.build(
        report_date, day_rows, year_rows, totals, by_country_year, day_list[-30:], cfg,
        os.path.join(site_dir, "index.html"), by_month=by_month_year, month_pages=month_list,
        pending_rows=pending_rows, restored_rows=restored_rows,
        notice=" ".join([monthly_notice] + ["ملاحظة: " + n for n in day_notes]).strip(),
        months_note=months_note,
        files={"docx": f"reports/report-{report_date}.docx",
               "xlsx": f"reports/report-{report_date}.xlsx",
               "csv": f"data/{report_date[:4]}.json"},
    )
    html_report.build_index(day_list, totals, cfg, os.path.join(site_dir, "archive.html"), report_date)

    store.log_run(
        conn,
        {
            "run_id": run_id,
            "started_at": started,
            "finished_at": store.stamp(),
            "raw_articles": len(articles),
            "filtered": len(records),
            "new_incidents": len(fresh),
            "sources": source_reports,
        },
    )

    run_summary = {
        "run_id": run_id,
        "date": report_date,
        "raw_articles": len(articles),
        "after_filter": len(records),
        "new_incidents": len(fresh),
        "duplicates_removed": dup_count,
        "link_check": link_check,
        "filter_stats": stats,
        "sources": source_reports,
        "day_totals": totals,
        "files": {
            "docx": os.path.relpath(docx_path, ROOT),
            "xlsx": os.path.relpath(xlsx_path, ROOT),
            "csv_day": os.path.relpath(csv_day, ROOT),
            "json_day": os.path.relpath(json_day, ROOT),
            "html": os.path.relpath(os.path.join(site_dir, "index.html"), ROOT),
        },
        "samples": [
            {k: r.get(k) for k in ("date", "country", "location", "party", "munition", "delivery",
                                   "killed", "injured", "impact", "title", "url", "source_name")}
            for r in sorted(fresh, key=lambda r: (r.get("killed") or 0), reverse=True)[:5]
        ],
    }

    cloud_send_off = (not cfg.get("telegram", {}).get("cloud_send", True)) and not args.force_send
    if cloud_send_off:
        run_summary["telegram_skipped"] = "الإرسال من السحابة مقفول (cloud_send=false) — التسليم من أجنت اللاب"
        log.info("الإرسال من السحابة مقفول — مفيش أي رسالة أو ملف هيتبعت من هنا")
    if not args.no_notify and not cloud_send_off:
        tg_cfg = cfg.get("telegram", {})
        page_url = f"{base}/" if base else ""
        messages = telegram_notify.build_messages(
            report_date, day_rows, totals, links, by_country_year,
            mode=tg_cfg.get("mode", "compact"), page_url=page_url,
            max_messages=int(tg_cfg.get("max_messages", 0) or 0),
        )
        run_summary["telegram_messages"] = len(messages)
        # الملفات الأول عشان تبقى فوق الرسائل (مع أول رسالة)
        sent_marker = os.path.join(ROOT, "state", "last_sent.json")
        already_sent = False
        if os.path.exists(sent_marker):
            try:
                info = json.load(open(sent_marker, encoding="utf-8"))
                # الإرسال يتحسب «تم» بس لو حصل جوه نافذة التسليم 17:00Z–20:00Z
                already_sent = (info.get("date") == report_date and bool(info.get("in_window")))
            except (ValueError, OSError):
                already_sent = False
        if already_sent and not args.force_send:
            run_summary["telegram_skipped"] = f"اتبعت خلاص النهاردة ({report_date}) — مفيش إرسال تاني"
            log.info("الإرسال اتعمل النهاردة قبل كده — مش هبعت تاني")
            tg_cfg = dict(tg_cfg, send_documents=False)
        pause_file = os.path.join(ROOT, "state", "send_paused.txt")
        if os.path.exists(pause_file):
            run_summary["telegram_skipped"] = "الإرسال متوقف مؤقتًا (state/send_paused.txt)"
            log.info("الإرسال متوقف مؤقتًا — مش هبعت أي ملف أو رسالة")
            tg_cfg = dict(tg_cfg, send_documents=False)
        if tg_cfg.get("send_documents", True):
            sent_docs = 0
            doc_log: list[dict] = []
            caption_world = (
                f"تقرير تراكمي — العالم: {len(year_all_rows)} واقعة من 1 يناير {report_date[:4]} "
                f"لحد {report_date} ({totals.get('year_countries', 0)} دولة). "
                f"وقائع النهاردة: {totals.get('day_incidents', 0)}"
            )
            # تقرير الدول العربية بيخرج من البوت القديم (Moktar) لو التوكن بتاعه متسجّل،
            # والتقرير العالمي + الإكسل من البوت الأساسي — عشان ما يوصلوش مرتين.
            arab_bot_env = "TELEGRAM_BOT_TOKEN_MOKTAR"
            arab_token_env = arab_bot_env if os.environ.get(arab_bot_env, "").strip() else "TELEGRAM_BOT_TOKEN"
            if arab_token_env != arab_bot_env:
                log.warning("سر %s مش متسجّل — تقرير الدول العربية هيتبعت من البوت الأساسي", arab_bot_env)
            for path, caption, token_env in (
                (cards_world_path, caption_world, "TELEGRAM_BOT_TOKEN"),
                (cards_arab_path,
                 f"تقرير تراكمي — الدول العربية الـ٢٢: {len(arab_year_rows)} واقعة من 1 يناير {report_date[:4]}",
                 arab_token_env),
                (xlsx_path, f"بيانات {report_date} — Excel (وقائع اليوم + كل السنة)", "TELEGRAM_BOT_TOKEN"),
            ):
                if not os.path.exists(path):
                    continue
                # لو telegram.send_pdf مفعّل: ملفات الورد بتتبعت PDF (بتفتح على الموبايل والتليجرام)
                if (tg_cfg.get("send_pdf") or args.pdf) and path.lower().endswith(".docx"):
                    from report.pdf_export import docx_to_pdf
                    pdf_path = docx_to_pdf(path, out_dir=os.path.dirname(path))
                    if pdf_path:
                        path = pdf_path
                        caption = caption + " — PDF"
                size_mb = os.path.getsize(path) / (1024 * 1024)
                if size_mb > telegram_notify.MAX_DOC_MB:
                    zpath = path + ".zip"
                    import zipfile
                    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                        zf.write(path, os.path.basename(path))
                    run_summary.setdefault("telegram_zip_fallbacks", []).append(os.path.basename(zpath))
                    info = telegram_notify.send_document_detail(
                        zpath, caption + f" (مضغوط — الحجم الأصلي {size_mb:.1f} ميجا)",
                        token_env=token_env)
                    doc_log.append(info)
                    sent_docs += 1 if info["ok"] else 0
                    continue
                info = telegram_notify.send_document_detail(path, caption, token_env=token_env)
                doc_log.append(info)
                sent_docs += 1 if info["ok"] else 0
            run_summary["telegram_documents"] = sent_docs
            run_summary["telegram_document_results"] = doc_log
        run_summary["telegram_sent"] = telegram_notify.send(messages)
        run_summary["telegram_delivery"] = telegram_notify.last_results()
        # ما نكتبش last_sent لو ده إرسال تاني لتقرير يوم قديم (مايضيّعش سجل النهاردة)
        write_marker = not (args.force_send and report_date != iso_date(now_local))
        if run_summary.get("telegram_sent") and write_marker:
            try:
                os.makedirs(os.path.join(ROOT, "state"), exist_ok=True)
                json.dump({"date": report_date, "at": store.stamp(),
                           "in_window": _in_delivery_window(noon=bool(tg_cfg.get("noon_send"))),
                           "messages": run_summary.get("telegram_sent"),
                           "documents": run_summary.get("telegram_documents", 0),
                           "chat_id": next((d.get("chat_id") for d in run_summary["telegram_delivery"]
                                            if d.get("chat_id")), ""),
                           "message_ids": [d.get("message_id") for d in run_summary["telegram_delivery"]
                                           if d.get("message_id")]},
                          open(os.path.join(ROOT, "state", "last_sent.json"), "w", encoding="utf-8"),
                          ensure_ascii=False)
            except OSError as exc:
                log.warning("مش قادر أكتب state/last_sent.json: %s", exc)

    os.makedirs(os.path.join(data_dir, "runs"), exist_ok=True)
    with open(os.path.join(data_dir, "runs", f"{run_id}.json"), "w", encoding="utf-8") as fh:
        json.dump(run_summary, fh, ensure_ascii=False, indent=1)

    print(json.dumps(run_summary, ensure_ascii=False, indent=1))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
