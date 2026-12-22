# ดึงประกาศ e-GP จากหน้า GISTDA แล้วสะสมลง data.json
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

PAGE = "https://www.gistda.or.th/th/procurement-egp/"
API = "https://www.gistda.or.th/wp-admin/admin-ajax.php?egp_lang=th"
UA = {"User-Agent": "Mozilla/5.0 (tender-filter personal use)"}
MAX_PAGES = int(os.environ.get("MAX_PAGES") or 5)   # รอบแรกอยากได้ย้อนหลังมาก ให้ตั้งค่านี้สูงขึ้นชั่วคราว
PER_PAGE = 50

TYPES = [("ยกเลิก", 5), ("เชิญชวน", 3), ("ราคากลาง", 1), ("ผู้ชนะ", 4), ("ผู้ได้รับการคัดเลือก", 4), ("TOR", 2), ("ร่าง", 2), ("แผน", 0)]
METHODS = [("e-bidding", 0), ("ประกวดราคาอิเล็กทรอนิกส์", 0), ("e-market", 1), ("ตลาดอิเล็กทรอนิกส์", 1), ("วิธีคัดเลือก", 2), ("เฉพาะเจาะจง", 3)]

def pick(table, text):
    return next((i for k, i in table if k in text), -1)

def iso(d):  # 22/12/2569 -> 2026-12-22
    dd, mm, yy = d.split("/")
    return f"{int(yy) - 543:04d}-{int(mm):02d}-{int(dd):02d}"

from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from pathlib import Path
from tempfile import NamedTemporaryFile

FILE = Path(__file__).resolve().with_name("data.json")
ORIGIN = "https://www.gistda.or.th"
NONCE_RE = re.compile(r"""(?:[\w-]*nonce(?:_egp)?|security)["']?\s*[:=]\s*["']([a-z0-9_-]{6,64})["']""", re.I)

def page_nonce(html):
    scripts = re.findall(r"<script\b[^>]*>.*?</script\s*>", html, re.I | re.S)
    candidates = set()
    for script in scripts:
        if re.search(r"egp|e-gp", script, re.I):
            candidates.update(NONCE_RE.findall(script))
    if len(candidates) == 1:
        return candidates.pop()
    values = set(NONCE_RE.findall(html))
    if len(values) == 1:
        return values.pop()
    raise ValueError(f"ระบุ nonce ของ e-GP ไม่ได้ (พบ {len(values)} ค่า) ตรวจหน้า GISTDA และชื่อฟิลด์")

def get(client, url, data=None):
    headers = {**UA, "Cache-Control": "no-cache"}
    if data is not None:
        headers.update({"Origin": ORIGIN, "Referer": PAGE, "X-Requested-With": "XMLHttpRequest",
                        "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
    req = urllib.request.Request(url, data=data, headers=headers)
    with client.open(req, timeout=60) as res:
        return res.read().decode("utf-8-sig")

def collect():
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    html = get(client, PAGE)
    nonce = os.getenv("NONCE") or page_nonce(html)
    rows = []
    for page in range(1, MAX_PAGES + 1):
        print("ขอข้อมูล e-GP หน้า", page, flush=True)
        body = urllib.parse.urlencode(dict(keyword="", type="", method="", start_date="", end_date="",
            action="gistda_egp_list", nonce=nonce, page=page, per_page=PER_PAGE)).encode()
        reply = get(client, API, body).strip()
        if reply == "-1":
            raise ValueError("GISTDA ตอบ -1 ตรวจ nonce ของ e-GP")
        obj = json.loads(reply)
        if not isinstance(obj, dict) or not obj.get("success"):
            raise ValueError("API ไม่ส่งรายการสำเร็จ ตรวจ action และรูปแบบข้อมูล")
        data = obj["data"]
        if not data["rows"]:
            raise ValueError(f"ไม่มีรายการในหน้า {page}")
        rows.extend(data["rows"])
        if page >= int(data["pagination"]["pages"]):
            break
    return rows

def main():
    old = {}
    if FILE.exists():
        saved = json.loads(FILE.read_text(encoding="utf-8"))
        if not saved.get("sample"):
            for row in saved["items"]:
                old[str(row[7])] = row
    for attempt in range(2):
        try:
            rows = collect()
            break
        except HTTPError as err:
            with err:
                minus_one = err.read(2048).strip() == b"-1"
            if err.code == 403 and minus_one and not attempt and not os.getenv("NONCE"):
                print("HTTP 403 (-1) ขอ nonce ใหม่อีกครั้ง")
                continue
            detail = "ตอบ -1 ตรวจ nonce และลบ NONCE ที่ตั้งค้างไว้" if minus_one else "ตรวจสิทธิ์การเข้าถึงและรูปแบบคำขอ"
            raise ValueError(f"HTTP {err.code} ที่ {urllib.parse.urlsplit(err.url).path} • {detail}") from None
    if not rows:
        raise ValueError("ไม่มีข้อมูล ตรวจ MAX_PAGES")
    for r in rows:
        t = r["title"]
        key = str(r["id"])
        if not t or not r["id"]:
            raise ValueError("ข้อมูลประกาศไม่ครบ")
        old[key] = [t, pick(TYPES, r["type"]), pick(METHODS, t), 0, iso(r["date"]), "", r["url"], key]
    items = sorted(old.values(), key=lambda x: x[4], reverse=True)[:3000]
    now = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
    payload = json.dumps(dict(sample=False, updated=now, items=items), ensure_ascii=False)
    with NamedTemporaryFile("w", dir=FILE.parent, delete=False, encoding="utf-8") as temp:
        temp.write(payload)
    Path(temp.name).replace(FILE)
    print("ดึงได้", len(rows), "รายการ รวมทั้งหมด", len(items))

if __name__ == "__main__":
    try:
        main()
    except (OSError, URLError, ValueError, KeyError, IndexError, TypeError) as exc:
        sys.exit(f"อัปเดตไม่ได้ เก็บ data.json เดิมไว้ • {exc}")
