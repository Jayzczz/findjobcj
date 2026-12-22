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

def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers=UA)
    return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")

# 1) หา nonce จากหน้าเว็บ
html = get(PAGE)
m = re.search(r'nonce["\']?\s*[:=]\s*["\']([0-9a-f]{6,})["\']', html, re.I)
nonce = os.environ.get("NONCE") or (m.group(1) if m else "")
if not nonce:
    sys.exit("หา nonce ในหน้าเว็บไม่เจอ (ดูวิธีแก้ใน README ข้อ 'ถ้าหา nonce ไม่เจอ')")

def fetch(page):
    body = urllib.parse.urlencode({"keyword": "", "type": "", "method": "", "start_date": "", "end_date": "",
                                   "action": "gistda_egp_list", "nonce": nonce, "page": page, "per_page": PER_PAGE}).encode()
    j = json.loads(get(API, body))
    if not j.get("success"):
        sys.exit("เซิร์ฟเวอร์ตอบกลับว่าไม่สำเร็จ: " + json.dumps(j, ensure_ascii=False)[:300])
    return j["data"]

# 2) โหลดของเดิม
old = {}
try:
    for it in json.load(open("data.json", encoding="utf-8"))["items"]:
        if it[7:8]: old[it[7]] = it
except Exception:
    pass

# 3) ดึงหน้าล่าสุด
got = 0
for p in range(1, MAX_PAGES + 1):
    d = fetch(p)
    for r in d["rows"]:
        t = r["title"]
        old[str(r["id"])] = [t, pick(TYPES, r["type"]), pick(METHODS, t), 0, iso(r["date"]), "", r["url"], str(r["id"])]
        got += 1
    if p >= d["pagination"]["pages"]:
        break
print("ดึงได้", got, "รายการ รวมทั้งหมด", len(old))
if not got:
    sys.exit("ไม่พบรายการ จึงไม่เขียนทับข้อมูลเดิม")

items = sorted(old.values(), key=lambda x: x[4], reverse=True)[:3000]
now = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
json.dump({"sample": False, "updated": now, "items": items}, open("data.json", "w", encoding="utf-8"), ensure_ascii=False)
