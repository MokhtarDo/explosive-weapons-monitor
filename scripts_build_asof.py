"""يبني تقرير يوم معيّن "لحد التاريخ" (PDF + Excel) لإعادة إرساله يدويًا."""
import os
import shutil
import sqlite3
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from report.pdf_export import docx_to_pdf  # noqa: E402

date = sys.argv[1]
out_dir = sys.argv[2]
os.makedirs(out_dir, exist_ok=True)

db = os.path.join(ROOT, "data", "incidents.db")
backup = os.path.join("/tmp", f"db-backup-{date}.sqlite")
shutil.copy2(db, backup)
conn = sqlite3.connect(db)
removed = conn.execute("DELETE FROM incidents WHERE date > ?", (date,)).rowcount
conn.commit()
conn.close()
print(f"[{date}] اتشال {removed} صف بعد التاريخ")

env = dict(os.environ, PAGES_URL="https://mokhtardo.github.io/explosive-weapons-monitor")
proc = subprocess.run([sys.executable, "main.py", "--reports-only", "--no-notify",
                       "--date", date, "--skip-page",
                       "--pages-url", "https://mokhtardo.github.io/explosive-weapons-monitor"],
                      cwd=ROOT, capture_output=True, text=True, env=env, timeout=600)
print(f"[{date}] build rc={proc.returncode}")
if proc.returncode != 0:
    print(proc.stdout[-1500:], proc.stderr[-1500:])

files = []
for name in (f"cards-world-{date}-cumulative.docx", f"cards-arab-{date}-cumulative.docx"):
    src = os.path.join(ROOT, "reports", name)
    if not os.path.exists(src):
        print(f"[{date}] مش موجود: {name}")
        continue
    pdf = docx_to_pdf(src, out_dir=out_dir)
    if pdf:
        files.append(pdf)
    dest_docx = os.path.join(out_dir, name)
    shutil.copy2(src, dest_docx)
    files.append(dest_docx)

xlsx = os.path.join(ROOT, "reports", f"report-{date}.xlsx")
if os.path.exists(xlsx):
    dest = os.path.join(out_dir, os.path.basename(xlsx))
    shutil.copy2(xlsx, dest)
    files.append(dest)

shutil.copy2(backup, db)
print(f"[{date}] القاعدة رجعت زي ما كانت")
for f in files:
    print("  ", f, round(os.path.getsize(f) / 1024), "KB")
