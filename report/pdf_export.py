"""تحويل تقارير الوورد لـPDF — عشان الملف يفتح على الموبايل والتليجرام.

بيستخدم LibreOffice (soffice) لو موجود على الجهاز/الرنر. لو مش موجود بيرجّع "" وبيقفل
على الوورد زي ما هو. التفعيل بمفتاح telegram.send_pdf في config/config.yml.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

log = logging.getLogger(__name__)

_CANDIDATES = ("soffice", "libreoffice", "loffice")


def find_soffice() -> str:
    for name in _CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return ""


def docx_to_pdf(docx_path: str, out_dir: str = "", timeout: int = 240) -> str:
    """يحوّل ملف وورد لـPDF ويرجّع مسار الـPDF، أو "" لو التحويل فشل."""
    if not docx_path or not os.path.exists(docx_path):
        return ""
    binary = find_soffice()
    if not binary:
        log.warning("محوّل PDF مش متسطّب (مفيش soffice) — هبعت الوورد زي ما هو")
        return ""
    out_dir = out_dir or os.path.dirname(docx_path)
    os.makedirs(out_dir, exist_ok=True)
    cmd = [binary, "--headless", "--norestore", "--convert-to", "pdf",
           "--outdir", out_dir, docx_path]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("فشل تحويل %s لـPDF: %s", os.path.basename(docx_path), exc)
        return ""
    pdf_path = os.path.join(out_dir, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")
    if proc.returncode != 0 or not os.path.exists(pdf_path) or os.path.getsize(pdf_path) < 1000:
        log.warning("تحويل %s لـPDF رجع فاضي/فشل: %s", os.path.basename(docx_path),
                    (proc.stderr or proc.stdout or "")[:200])
        return ""
    log.info("اتحوّل لـPDF: %s (%.0f كيلو)", os.path.basename(pdf_path),
             os.path.getsize(pdf_path) / 1024)
    return pdf_path
