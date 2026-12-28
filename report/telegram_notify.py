"""إشعار تليجرام يومي عبر بوت مجاني (اختياري).
محتاج سرّين في الريبو: TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID.
لو مش موجودين، التطبيق بيكمّل عادي من غير إشعار.

الرسالة: عدد وقائع اليوم + كل واقعة ببياناتها ولينك مصدرها + لينك ملف الورد والإكسل.
تليجرام بيحدد الرسالة بـ4096 حرف، فالرسالة بتتقسم لعدة رسائل لو لازم.
"""
from __future__ import annotations

import html
import json
import logging
import os

import requests

from extract.dedupe import normalize_url

log = logging.getLogger(__name__)

MAX_LEN = 3800
MAX_DOC_MB = 45     # حد تليجرام للبوت 50 ميجا — بنسيب هامش

# سجل نتايج الإرسال (chat id + message id) عشان نقدر نثبت إن الرسالة وصلت
_LAST_RESULTS: list[dict] = []


def last_results() -> list[dict]:
    return list(_LAST_RESULTS)
MAX_URL_LEN = 120   # فوق كده الرابط بيعطّل الرسالة، فبنستخدم رابط صفحة اليوم
_CHAT_ID_CACHE: str | None = None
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


def _header(date: str, totals: dict, links: dict, by_country: list[dict] | None) -> str:
    """رأس الرسالة الأولى: التاريخ + عدد اليوم + العدادات التراكمية + أعلى ١٠ دول."""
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
        head.append(" | ".join(f"{_esc(c.get('country') or 'غير محدد')} {c.get('incidents', 0)}" for c in top))
    head.append("")
    head.append("<b>كل الوقائع بسطر لكل واحدة:</b>")
    return "\n".join(head)


def build_messages(date: str, day_rows: list[dict], totals: dict, links: dict,
                   by_country: list[dict] | None = None, mode: str = "compact",
                   page_url: str = "", max_messages: int = 0) -> list[str]:
    """رسائل اليوم: رأس في الأولى + كل الوقائع موزّعة على رسائل متتالية (كل واحدة < 4000 حرف).
    لو عدد الرسائل تعدّى max_messages، الباقي بيتجمّع في ملف الورد المرفق
    وآخر رسالة بتقول عدد الباقي والإجمالي."""
    header = _header(date, totals, links, by_country)
    if not day_rows:
        return [header + "\nمفيش وقائع مطابقة للمعايير النهاردة."]

    lines = [
        _line_compact(i, row, page_url) if mode == "compact" else _incident_line(i, row, date)
        for i, row in enumerate(day_rows, start=1)
    ]

    chunks: list[list[str]] = []
    current: list[str] = []
    current_len = len(header)
    for line in lines:
        if current and current_len + len(line) + 1 > MAX_LEN:
            chunks.append(current)
            current, current_len = [], 0
        current.append(line)
        current_len += len(line) + 1
    if current:
        chunks.append(current)

    dropped = 0
    if max_messages and len(chunks) > max_messages:
        dropped = sum(len(c) for c in chunks[max_messages:])
        chunks = chunks[:max_messages]

    messages: list[str] = []
    shown = 0
    for idx, chunk in enumerate(chunks):
        body = "\n".join(chunk)
        if idx == 0:
            messages.append(header + "\n" + body)
        else:
            messages.append(f"<b>تكملة وقائع {_esc(date)} ({shown + 1}–)</b>\n" + body)
        shown += len(chunk)

    if dropped:
        messages[-1] += (f"\n… باقي الوقائع ({dropped} واقعة) في ملف الورد المرفق — "
                         f"الإجمالي {len(day_rows)} واقعة.")
    return messages


def _chat_id_from_updates(token: str) -> str:
    """لو TELEGRAM_CHAT_ID مش موجود: بنجيب آخر شات بعت /start للبوت من getUpdates."""
    try:
        resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=25)
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("تعذّر جلب chat id من getUpdates: %s", exc)
        return ""
    if not data.get("ok"):
        log.warning("تليجرام رفض getUpdates: HTTP %s — %s",
                    resp.status_code, data.get("description", "بدون وصف"))
        return ""
    found = []
    for upd in data.get("result", []) or []:
        msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            found.append((int(upd.get("update_id", 0)), str(chat["id"])))
    log.info("getUpdates: %s تحديث متاح", len(data.get("result", []) or []))
    if not found:
        return ""
    return max(found)[1]


def _state_dir() -> str:
    """مجلد الحالة (قابل للتغيير في الاختبارات عبر TELEGRAM_STATE_DIR)."""
    return os.environ.get("TELEGRAM_STATE_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state")


def _saved_chat_id() -> str:
    """chat id محفوظ من تشغيل سابق (state/telegram_chat_id.json أو offset بتاع الأوامر)."""
    root = os.path.dirname(_state_dir())
    for rel, key in (("state/telegram_chat_id.json", "chat_id"),
                     ("state/telegram_offset.json", "allowed_chat_id")):
        path = os.path.join(root, rel)
        if os.path.exists(path):
            try:
                val = str(json.load(open(path, encoding="utf-8")).get(key, "") or "").strip()
            except (ValueError, OSError):
                val = ""
            if val:
                return val
    return ""


def save_chat_id(chat_id: str) -> None:
    """نحفظ الـchat id عشان المرات الجاية ما نحتاجش getUpdates."""
    if not chat_id:
        return
    try:
        os.makedirs(_state_dir(), exist_ok=True)
        json.dump({"chat_id": chat_id}, open(os.path.join(_state_dir(), "telegram_chat_id.json"),
                                             "w", encoding="utf-8"))
    except OSError:
        pass


def resolve_chat_id(token: str) -> str:
    """الترتيب: السر TELEGRAM_CHAT_ID، وبعده chat id محفوظ، وبعده آخر شات في getUpdates."""
    global _CHAT_ID_CACHE
    explicit = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if explicit:
        return explicit
    if _CHAT_ID_CACHE is None:
        saved = _saved_chat_id()
        if saved:
            _CHAT_ID_CACHE = saved
            log.info("chat id من الحالة المحفوظة: %s", saved)
            return _CHAT_ID_CACHE
        _CHAT_ID_CACHE = _chat_id_from_updates(token)
        if _CHAT_ID_CACHE:
            save_chat_id(_CHAT_ID_CACHE)
        if _CHAT_ID_CACHE:
            log.info("chat id اتحدد أوتوماتيك من getUpdates (آخر شات بعت /start)")
        else:
            log.warning("مفيش chat id: مفيش سر TELEGRAM_CHAT_ID ومفيش رسائل في getUpdates "
                        "(لازم حد يفتح البوت ويبعت /start مرة واحدة)")
    return _CHAT_ID_CACHE


def send_text(message: str, token_env: str = "TELEGRAM_BOT_TOKEN") -> bool:
    token = os.environ.get(token_env, "").strip()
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
            _LAST_RESULTS.append({"kind": "message", "chat_id": chat_id, "ok": False,
                                  "error": f"HTTP {resp.status_code}"})
            return False
        try:
            result = (resp.json().get("result") or {})
        except ValueError:
            result = {}
        _LAST_RESULTS.append({"kind": "message", "chat_id": chat_id,
                              "message_id": result.get("message_id"), "ok": True, "error": ""})
        return True
    except requests.RequestException as exc:
        log.error("فشل إرسال تليجرام: %s", exc)
        return False


def send_document_detail(path: str, caption: str = "", token_env: str = "TELEGRAM_BOT_TOKEN") -> dict:
    """بيبعت ملف ويرجّع تفاصيل: اسم الملف + ok/failed + رسالة الخطأ. بيحاول مرتين عند أخطاء الشبكة.

    token_env: اسم متغيّر البيئة اللي فيه توكن البوت اللي هيبعت (الافتراضي البوت الأساسي).
    """
    info = {"file": os.path.basename(path), "ok": False, "error": ""}
    token = os.environ.get(token_env, "").strip()
    if not token:
        info["error"] = f"{token_env} مش موجود"
        return info
    if not os.path.exists(path):
        info["error"] = "الملف مش موجود"
        return info
    chat_id = resolve_chat_id(token)
    if not chat_id:
        info["error"] = "مش لاقي chat_id"
        return info
    for attempt in (1, 2):
        try:
            with open(path, "rb") as fh:
                resp = requests.post(
                    f"https://api.telegram.org/bot{token}/sendDocument",
                    data={"chat_id": chat_id, "caption": caption[:900]},
                    files={"document": (os.path.basename(path), fh)},
                    timeout=180,
                )
        except requests.RequestException as exc:
            info["error"] = str(exc)[:200]
            log.warning("محاولة %s لإرسال %s فشلت: %s", attempt, os.path.basename(path), exc)
            continue
        if resp.status_code == 200:
            log.info("تم إرسال الملف %s", os.path.basename(path))
            info["ok"] = True
            info["error"] = ""
            try:
                result = (resp.json().get("result") or {})
            except ValueError:
                result = {}
            info["message_id"] = result.get("message_id")
            info["chat_id"] = chat_id
            _LAST_RESULTS.append({"kind": "document", "chat_id": chat_id,
                                  "file": info["file"], "message_id": info.get("message_id"),
                                  "ok": True, "error": ""})
            return info
        info["error"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
        log.error("تليجرام رفض الملف %s: %s", os.path.basename(path), info["error"])
        if resp.status_code != 429:
            return info
    return info


def send_document(path: str, caption: str = "", token_env: str = "TELEGRAM_BOT_TOKEN") -> bool:
    """بيبعت ملف (ورد/إكسل) على نفس الشات كمرفق."""
    return send_document_detail(path, caption, token_env=token_env)["ok"]


def send(messages: list[str], token_env: str = "TELEGRAM_BOT_TOKEN") -> int:
    """بيبعت الرسائل بالترتيب ويرجع عدد اللي اتبعت فعلًا.
    محتاج توكن البوت (token_env)؛ الـchat id بيتجاب أوتوماتيك لو مش متسجّل."""
    token = os.environ.get(token_env, "").strip()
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
