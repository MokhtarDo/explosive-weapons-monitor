"""حارس التسليم اليومي — الأساس اللي بيضمن إن محمد يوصله التقرير جوه النافذة.

بيشتغل من workflow الـcommands كل ٣٠ دقيقة:
- لو وقت القاهرة جوه 19:45–20:30، والإرسال النهاردة لسه ما حصلش (in_window=true)،
  بيطلب تشغيل daily-monitor عبر GitHub API.
- بيسجل كل محاولة في state/delivery_attempts.json (الوقت والنتيجة).
- لو حاول ومفيش إرسال بعد 20 دقيقة، بيحاول تاني — بحد أقصى محاولتين في اليوم.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
CAIRO = ZoneInfo("Africa/Cairo")
WINDOW_START = 19 * 60 + 45   # 19:45 القاهرة
WINDOW_END = 20 * 60 + 30     # 20:30 القاهرة
RETRY_AFTER_MIN = 20
MAX_ATTEMPTS = 2


def _load(path: str) -> dict:
    if os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except (ValueError, OSError):
            return {}
    return {}


def _save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)


def in_window(now: datetime) -> bool:
    minutes = now.hour * 60 + now.minute
    return WINDOW_START <= minutes <= WINDOW_END


def decide(now: datetime, sent: dict, attempts: dict) -> tuple[str, str]:
    """(القرار, السبب). القرار: done / wait / maxed / dispatch"""
    today = now.strftime("%Y-%m-%d")
    if sent.get("date") == today and sent.get("in_window"):
        return "done", "اتبعث النهاردة جوه النافذة"
    if not in_window(now):
        return "wait", f"برّه النافذة (القاهرة {now.strftime('%H:%M')})"
    info = attempts.get(today) or {}
    count = int(info.get("count", 0))
    if count >= MAX_ATTEMPTS:
        return "maxed", f"وصلنا الحد الأقصى ({count} محاولات)"
    last_at = info.get("last_at", "")
    if last_at:
        try:
            last = datetime.fromisoformat(last_at)
            if now - last < timedelta(minutes=RETRY_AFTER_MIN):
                left = RETRY_AFTER_MIN - int((now - last).total_seconds() // 60)
                return "wait", f"آخر محاولة قبل {int((now - last).total_seconds() // 60)} دقيقة — هستنى {left} دقيقة"
        except ValueError:
            pass
    return "dispatch", "التسليم لسه ما حصلش جوه النافذة"


def dispatch() -> tuple[bool, str]:
    repo = os.environ.get("GITHUB_REPOSITORY", "MokhtarDo/explosive-weapons-monitor")
    try:
        out = subprocess.run(
            ["gh", "api", "-X", "POST",
             f"repos/{repo}/actions/workflows/daily.yml/dispatches", "-f", "ref=main"],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:200]
    if out.returncode == 0:
        return True, ""
    return False, (out.stderr or out.stdout or "فشل غير معروف")[:200]


def main() -> int:
    now = datetime.now(CAIRO)
    sent_path = os.path.join(ROOT, "state", "last_sent.json")
    attempts_path = os.path.join(ROOT, "state", "delivery_attempts.json")
    sent, attempts = _load(sent_path), _load(attempts_path)
    action, reason = decide(now, sent, attempts)
    print(f"[{now.strftime('%Y-%m-%d %H:%M')} القاهرة] القرار: {action} — {reason}")
    if action != "dispatch":
        return 0
    ok, err = dispatch()
    today = now.strftime("%Y-%m-%d")
    info = attempts.get(today) or {"count": 0}
    info["count"] = int(info.get("count", 0)) + 1
    info["last_at"] = now.isoformat()
    info["last_result"] = "ok" if ok else f"failed: {err}"
    attempts[today] = info
    _save(attempts_path, attempts)
    print(f"طلب تشغيل daily-monitor: {'نجح' if ok else 'فشل — ' + err}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
