#!/usr/bin/env python3
"""دورة أوامر البوت: بيقرأ رسائل تليجرام الجديدة، وبيرد على أوامر محمد بس.

بيشتغل من GitHub Actions كل ٣٠ دقيقة، وبيحفظ آخر update_id في state/telegram_offset.json.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta

import requests
import yaml

from bot import commands as bot_commands
from store import db as store

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(ROOT, "state", "telegram_offset.json")
OUT_DIR = os.path.join(ROOT, "reports", "bot")
log = logging.getLogger("commands")


def load_yaml(rel: str) -> dict:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def local_tz(name: str):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        from datetime import timedelta, timezone
        return timezone(timedelta(hours=2))


def api(token: str, method: str, payload: dict | None = None, timeout: int = 30) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        if payload is None:
            resp = requests.get(url, timeout=timeout)
        else:
            resp = requests.post(url, json=payload, timeout=timeout)
        return resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.error("فشل نداء %s: %s", method, exc)
        return {"ok": False}


def send_message(token: str, chat_id: str, text: str) -> bool:
    res = api(token, "sendMessage", {
        "chat_id": chat_id, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": True,
    })
    if not res.get("ok"):
        log.error("فشل إرسال رسالة: %s", res.get("description"))
    return bool(res.get("ok"))


def send_file(token: str, chat_id: str, path: str, caption: str = "") -> bool:
    if not os.path.exists(path):
        return False
    try:
        with open(path, "rb") as fh:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendDocument",
                data={"chat_id": chat_id, "caption": caption[:900]},
                files={"document": (os.path.basename(path), fh)},
                timeout=180,
            )
        if resp.status_code != 200:
            log.error("فشل إرسال ملف %s: %s %s", path, resp.status_code, resp.text[:200])
            return False
        return True
    except requests.RequestException as exc:
        log.error("فشل إرسال ملف %s: %s", path, exc)
        return False


def main() -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                        datefmt="%H:%M:%S")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        log.error("TELEGRAM_BOT_TOKEN مش موجود — مفيش أوامر تتنفذ")
        return 0

    cfg = load_yaml("config/config.yml")
    tz = local_tz(cfg.get("timezone", "Africa/Cairo"))
    today = datetime.now(tz).strftime("%Y-%m-%d")
    state = bot_commands.load_state(STATE_PATH)
    offset = int(state.get("offset", 0) or 0)
    # لو التوكن اتغير (بوت تاني) الأوفست القديم مالوش معنى — نبدأ من الصفر
    import hashlib
    token_fp = hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]
    if state.get("token_fp") != token_fp:
        # أول تشغيل بعد التحديث أو توكن جديد: الأوفست القديم مش مضمون إنه لنفس البوت
        if state.get("offset"):
            log.warning("التوكن اتغير أو مفيش بصمة محفوظة — هصفّر الأوفست القديم")
        offset = 0
    state["token_fp"] = token_fp
    allowed = (os.environ.get("TELEGRAM_CHAT_ID", "").strip()
               or str(state.get("allowed_chat_id", "") or ""))

    res = api(token, "getUpdates", {"offset": offset, "timeout": 0, "limit": 50})
    for attempt in range(2):
        if res.get("ok"):
            break
        # انقطاع شبكة عابر في تليجرام ما يفشّلش الوركفلو — بنحاول تاني وبعدين نخرج بهدوء
        log.warning("getUpdates محاولة %s فشلت: %s", attempt + 1, res.get("description"))
        import time as _time
        _time.sleep(10 * (attempt + 1))
        res = api(token, "getUpdates", {"offset": offset, "timeout": 0, "limit": 50})
    if not res.get("ok"):
        log.error("getUpdates فشل بعد محاولتين (%s) — الأوفست زي ما هو والمحاولة الجاية هتجيب الرسائل",
                  res.get("description"))
        return 0
    updates = res.get("result", []) or []
    log.info("تحديثات جديدة: %s (offset=%s)", len(updates), offset)

    conn = store.connect(os.path.join(ROOT, cfg.get("paths", {}).get("data_dir", "data"), "incidents.db"))
    handled = 0
    max_update = offset - 1 if offset else 0
    for upd in updates:
        max_update = max(max_update, int(upd.get("update_id", 0)))
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id") or "")
        text = msg.get("text") or ""
        if not chat_id or not text:
            continue
        # لو الأوفست ضاع، منردّش على رسائل أقدم من ساعتين (حماية من تكرار الردود)
        msg_ts = msg.get("date")
        if msg_ts:
            age = datetime.now(tz) - datetime.fromtimestamp(int(msg_ts), tz)
            if age > timedelta(hours=2):
                log.info("تخطّيت رسالة قديمة (%s) من %s", age, chat_id)
                continue
        if not allowed:
            # أول تشات بيظهر هو صاحب البوت (محمد) — بنقفله ونحفظه
            allowed = chat_id
            state["allowed_chat_id"] = allowed
            log.info("قفلت البوت على الشات %s", allowed)
        if chat_id != allowed:
            log.warning("تجاهلت رسالة من شات غير مصرّح له: %s", chat_id)
            continue
        messages, files = bot_commands.handle(conn, cfg, chat_id, text, today, OUT_DIR)
        for m in messages:
            send_message(token, chat_id, m)
        for f in files:
            send_file(token, chat_id, f, os.path.basename(f))
        handled += 1

    conn.close()
    state["offset"] = max_update + 1
    state["last_run"] = datetime.now(tz).isoformat(timespec="seconds")
    bot_commands.save_state(STATE_PATH, state)
    log.info("تمت معالجة %s رسالة. الأوفست الجديد: %s", handled, state["offset"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
