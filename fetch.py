# อ่านไฟล์ CSV จาก SOURCE_URL แล้วเขียน data.json
# หัวตาราง: title,type,method,budget,announce,close,url  (วันที่แบบ 2026-12-31 ปี ค.ศ.)
import csv, io, json, os, urllib.request
from datetime import datetime, date, timezone, timedelta

TYPES = ["แผน", "ราคากลาง", "TOR", "เชิญชวน", "ผู้ชนะ"]
METHODS = ["e-bidding", "e-market", "คัดเลือก", "เฉพาะเจาะจง"]

def find(words, text):
    return next((i for i, w in enumerate(words) if w in text), -1)

url = os.environ.get("SOURCE_URL")
if not url:
    print("ยังไม่ได้ตั้ง SOURCE_URL ใช้ข้อมูลตัวอย่างต่อไป")
    raise SystemExit
text = urllib.request.urlopen(url, timeout=60).read().decode("utf-8-sig")
items = []
for r in csv.DictReader(io.StringIO(text)):
    date.fromisoformat(r["announce"]); date.fromisoformat(r["close"])
    items.append([r["title"], find(TYPES, r["type"]), find(METHODS, r["method"]),
                  float(r["budget"].replace(",", "")), r["announce"], r["close"], r["url"]])
if not items:
    raise SystemExit("ไม่พบรายการ จึงไม่เขียนทับข้อมูลเดิม")
now = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
with open("data.json", "w", encoding="utf-8") as f:
    json.dump({"sample": False, "updated": now, "items": items}, f, ensure_ascii=False)
