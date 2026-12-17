"""إشعار تليجرام يومي عبر بوت مجاني (اختياري).
محتاج سرّين في الريبو: TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID.
لو مش موجودين، التطبيق بيكمّل عادي من غير إشعار.

الرسالة: عدد وقائع اليوم + كل واقعة ببياناتها ولينك مصدرها + لينك ملف الورد والإكسل.
تليجرام بيحدد الرسالة بـ4096 حرف، فالرسالة بتتقسم لعدة رسائل لو لازم.
"""
from __future__ import annotations

import html
import logging
import os

import requests

from extract.dedupe import normalize_url

log = logging.getLogger(__name__)

MAX_LEN = 3800
MAX_URL_LEN = 120   # فوق كده الرابط بيعطّل الرسالة، فبنستخدم رابط صفحة اليوم
_CHAT_ID_CACHE: str | None = None          # أقل من حد تليجرام (4096) عشان الأمان
# مفيش حد أقصى لعدد الرسائل: كل وقائع اليوم بتتبعت، لو طالت بتتقسم على رسائل متتالية


def _esc(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=False)


def _incident_line(index: int, row: dict, report_date: str = "") -> str:
    """سطر واحد لكل واقعة: الدولة — المكان | التاريخ (لو مش يوم التقرير) | القتلى | المصابين | الذخيرة | اللي اتضرر | اللينك."""
    country = _esc(row.get("country") or "غير محدد")
    place = row.get("location") or ""
    head = f"<b>{index})</b> {country}"
    if place and place != "غير محدد":
        head += f" — {_esc(place)}"
    parts = []
    if row.get("date") and row.get("date") != report_date:
        parts.append(_esc(row["date"]))
    if row.get("killed") is not None:
        parts.append(f"{row['killed']} قتيل")
    if row.get("injured") is not None:
        parts.append(f"{row['injured']} مصاب")
    munition = row.get("munition") or ""
    if munition and munition != "غير محدد":
        parts.append(_esc(munition))
    impact = row.get("impact") or ""
    if impact and impact != "غير محدد":
        parts.append(_esc(impact))
    source = _esc(row.get("source_name") or "المصدر")
    if row.get("url"):
        parts.append(f"<a href=\"{_esc(row['url'])}\">{source}</a>")
    return head + (" | " + " | ".join(parts) if parts else "")


def _line_compact(index: int, row: dict, page_url: str = "") -> str:
    """سطر مختصر: الدولة | المكان | القتلى | نوع الذخيرة | لينك."""
    country = _esc(row.get("country") or "غير محدد")
    raw_place = (row.get("location") or "غير محدد").split()
    place = _esc(" ".join(raw_place[:4]) if raw_place else "غير محدد")
    killed = f"{row['killed']} قتيل" if row.get("killed") is not None else "قتلى غير مسجلين"
    munition = row.get("munition") or "غير محدد"
    munition = _esc(munition) if munition != "غير محدد" else "ذخيرة غير محددة"
    url = normalize_url(row.get("url") or "")
    label = _esc(row.get("source_name") or "المصدر")
    if not url:
        link = "بدون لينك"
    elif len(url) > MAX_URL_LEN and page_url:
        link = f"<a href=\"{_esc(page_url)}#i{index}\">الواقعة والمصدر</a>"
    else:
        link = f"<a href=\"{_esc(url)}\">{label}</a>"
    return f"<b>{index})</b> {country} | {place} | {killed} | {munition} | {link}"


def build_messages(date: str, day_rows: list[dict], totals: dict, links: dict,
                   by_country: list[dict] | None = None, mode: str = "compact",
                   page_url: str = "", max_messages: int = 0) -> list[str]:
    """رسالة أولى بعدد اليوم وروابط الملفات، وبعدها كل الوقائع موزّعة على رسائل متتالية."""
    head = [
        f"<b>رصد الأسلحة المتفجرة — {_esc(date)}</b>",
        f"النهارده <b>{totals.get('day_incidents', 0)}</b> واقعة موثّقة.",
        f"قتلى (مسجّل): <b>{totals.get('day_killed', 0)}</b> | مصابين: <b>{totals.get('day_injured', 0)}</b>",
        f"عداد {date[:4]}: {totals.get('year_incidents', 0)} واقعة، {totals.get('year_killed', 0)} قتيل، "
        f"{totals.get('year_countries', 0)} دولة",
    ]
    if links.get("page"):
        head.append(f"صفحة اليوم: {_esc(links['page'])}")
    files = []
    if links.get("docx"):
        files.append(f"<a href=\"{_esc(links['docx'])}\">ملف Word</a>")
    if links.get("xlsx"):
        files.append(f"<a href=\"{_esc(links['xlsx'])}\">ملف Excel</a>")
    if files:
        head.append(" | ".join(files))
    if by_country:
        head.append("")
        head.append(f"<b>العداد التراكمي — أعلى ١٠ دول من 1 يناير {_esc(date[:4])} لحد النهاردة:</b>")
        top = [c for c in by_country if c.get("incidents")][:10]
        parts = [f"{_esc(c.get('country') or 'غير محدد')} {c.get('incidents', 0)}" for c in top]
        line = " | ".join(parts)
        while len(line) > 700:
            cut = line.rfind(" | ", 0, 700)
            if cut <= 0:
                break
            head.append(line[:cut])
            line = line[cut + 3:]
        if line:
            head.append(line)
    head.append("")
    head.append("<b>كل الوقائع بسطر لكل واحدة:</b>")

    messages: list[str] = []
    current = "\n".join(head)
    truncated = False
    for i, row in enumerate(day_rows, start=1):
        line = _line_compact(i, row, page_url) if mode == "compact" else _incident_line(i, row, date)
        block = "\n" + line
        if len(current) + len(block) > MAX_LEN:
            messages.append(current)
            if max_messages and len(messages) >= max_messages:
                truncated = True
                break
            current = f"<b>تكملة وقائع {_esc(date)} ({i}–)</b>"
        current += block
    if truncated:
        messages[-1] += "\n… باقي الوقائع في ملف الورد المرفق."
    if not day_rows:
        messages.append(current + "\nمفيش وقائع مطابقة للمعايير النهاردة.")
    elif not truncated:
        messages.append(current)
    return messages


def _chat_id_from_updates(token: str) -> str:
    """لو TELEGRAM_CHAT_ID مش موجود: بنجيب آخر شات بعت /start للبوت من getUpdates."""
    try:
        resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=25)
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("تعذّر جلب chat id من getUpdates: %s", exc)
        return ""
    found = []
    for upd in data.get("result", []) or []:
        msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            found.append((int(upd.get("update_id", 0)), str(chat["id"])))
    if not found:
        return ""
    return max(found)[1]


def resolve_chat_id(token: str) -> str:
    """ترتيب الاختيار: السر TELEGRAM_CHAT_ID، وبعده آخر شات في getUpdates."""
    global _CHAT_ID_CACHE
    explicit = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if explicit:
        return explicit
    if _CHAT_ID_CACHE is None:
        _CHAT_ID_CACHE = _chat_id_from_updates(token)
        if _CHAT_ID_CACHE:
            log.info("chat id اتحدد أوتوماتيك من getUpdates (آخر شات بعت /start)")
        else:
            log.warning("مفيش chat id: مفيش سر TELEGRAM_CHAT_ID ومفيش رسائل في getUpdates "
                        "(لازم حد يفتح البوت ويبعت /start مرة واحدة)")
    return _CHAT_ID_CACHE


def send_text(message: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return False
    chat_id = resolve_chat_id(token)
    if not chat_id:
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=30,
        )
        if resp.status_code != 200:
            log.error("تليجرام رفض الإشعار: %s %s", resp.status_code, resp.text[:300])
            return False
        return True
    except requests.RequestException as exc:
        log.error("فشل إرسال تليجرام: %s", exc)
        return False


def send_document(path: str, caption: str = "") -> bool:
    """بيبعت ملف (ورد/إكسل) على نفس الشات كمرفق."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or not os.path.exists(path):
        return False
    chat_id = resolve_chat_id(token)
    if not chat_id:
        return False
    try:
        with open(path, "rb") as fh:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendDocument",
                data={"chat_id": chat_id, "caption": caption[:900]},
                files={"document": (os.path.basename(path), fh)},
                timeout=120,
            )
        if resp.status_code != 200:
            log.error("تليجرام رفض الملف %s: %s %s", os.path.basename(path), resp.status_code, resp.text[:200])
            return False
        log.info("تم إرسال الملف %s", os.path.basename(path))
        return True
    except requests.RequestException as exc:
        log.error("فشل إرسال الملف %s: %s", path, exc)
        return False


def send(messages: list[str]) -> int:
    """بيبعت الرسائل بالترتيب ويرجع عدد اللي اتبعت فعلًا.
    محتاج TELEGRAM_BOT_TOKEN بس؛ الـchat id بيتجاب أوتوماتيك لو مش متسجّل."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        log.info("إشعار تليجرام متخطّى: TELEGRAM_BOT_TOKEN مش موجود في الأسرار")
        return 0
    if not resolve_chat_id(token):
        log.info("إشعار تليجرام متخطّى: مفيش chat id")
        return 0
    sent = 0
    for msg in messages:
        if send_text(msg):
            sent += 1
    log.info("تم إرسال %s رسالة تليجرام", sent)
    return sent
