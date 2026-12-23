import json
import os
import re
import sys
import urllib.parse
import urllib.request

from datetime import datetime, timezone, timedelta
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from pathlib import Path
from tempfile import NamedTemporaryFile


# ==========================
# ตั้งค่าการดึงข้อมูล
# ==========================

ORIGIN = "https://www.gistda.or.th"

PAGE = ORIGIN + "/th/procurement-egp/"

API = ORIGIN + "/wp-admin/admin-ajax.php?egp_lang=th"

FILE = Path(__file__).resolve().with_name("data.json")

MAX_PAGES = int(os.environ.get("MAX_PAGES") or 5)

PER_PAGE = 50

UA = {
    "User-Agent": "Mozilla/5.0 (tender-filter personal use)"
}


# ==========================
# ประเภทประกาศ
# ==========================

TYPES = [
    ("ยกเลิก", 5),
    ("เชิญชวน", 3),
    ("ราคากลาง", 1),
    ("ผู้ชนะ", 4),
    ("ผู้ได้รับการคัดเลือก", 4),
    ("TOR", 2),
    ("ร่าง", 2),
    ("แผน", 0)
]

METHODS = [
    ("e-bidding", 0),
    ("ประกวดราคาอิเล็กทรอนิกส์", 0),
    ("e-market", 1),
    ("ตลาดอิเล็กทรอนิกส์", 1),
    ("วิธีคัดเลือก", 2),
    ("เฉพาะเจาะจง", 3)
]


def pick(table, text):
    return next(
        (i for k, i in table if k in text),
        -1
    )


# แปลงวันที่ พ.ศ. เป็น ค.ศ.
def iso(d):
    dd, mm, yy = d.split("/")
    return f"{int(yy)-543:04d}-{int(mm):02d}-{int(dd):02d}"


# ==========================
# ค้นหา nonce ของ e-GP
# ==========================

NONCE_RE = re.compile(
    r"""(?:[\w-]*nonce(?:_egp)?|security)["']?\s*[:=]\s*["']([a-z0-9_-]{6,64})["']""",
    re.I
)


def page_nonce(html):

    scripts = re.findall(
        r"<script\b[^>]*>.*?</script\s*>",
        html,
        re.I | re.S
    )

    candidates = set()

    for script in scripts:

        if re.search(r"egp|e-gp", script, re.I):
            candidates.update(
                NONCE_RE.findall(script)
            )

    if len(candidates) == 1:
        return candidates.pop()

    values = set(NONCE_RE.findall(html))

    if len(values) == 1:
        return values.pop()

    raise ValueError(
        f"ระบุ nonce ของ e-GP ไม่ได้ พบ {len(values)} ค่า"
    )


# ==========================
# เชื่อมต่อเว็บไซต์
# ==========================

def get(client, url, data=None):

    headers = {
        **UA,
        "Cache-Control": "no-cache"
    }

    if data is not None:

        headers.update({
            "Origin": ORIGIN,
            "Referer": PAGE,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Content-Type":
                "application/x-www-form-urlencoded"
        })

    req = urllib.request.Request(
        url,
        data=data,
        headers=headers
    )

    with client.open(req, timeout=60) as res:
        return res.read().decode("utf-8-sig")


# ==========================
# ดึงข้อมูลจาก GISTDA
# ==========================

def collect():

    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(
            CookieJar()
        )
    )

    print("กำลังเชื่อมต่อ GISTDA...", flush=True)

    html = get(client, PAGE)

    nonce = os.getenv("NONCE") or page_nonce(html)

    print("พบ nonce แล้ว", flush=True)

    rows = []

    for page in range(1, MAX_PAGES + 1):

        print(
            f"กำลังดึงข้อมูลหน้า {page}",
            flush=True
        )

        body = urllib.parse.urlencode({
            "keyword": "",
            "type": "",
            "method": "",
            "start_date": "",
            "end_date": "",
            "action": "gistda_egp_list",
            "nonce": nonce,
            "page": page,
            "per_page": PER_PAGE
        }).encode()

        reply = get(client, API, body).strip()

        if reply == "-1":
            raise ValueError(
                "GISTDA ตอบ -1 กรุณาตรวจสอบ nonce"
            )

        obj = json.loads(reply)

        if not isinstance(obj, dict) or not obj.get("success"):
            raise ValueError(
                "API ไม่ส่งรายการสำเร็จ"
            )

        data = obj["data"]

        if not data["rows"]:
            raise ValueError(
                f"ไม่พบรายการในหน้า {page}"
            )

        rows.extend(data["rows"])

        print(
            f"พบ {len(data['rows'])} รายการ",
            flush=True
        )

        if page >= int(data["pagination"]["pages"]):
            break

    return rows


# ==========================
# บันทึกข้อมูล
# ==========================

def main():

    old = {}

    # อ่านข้อมูลเดิม
    if FILE.exists():

        saved = json.loads(
            FILE.read_text(encoding="utf-8")
        )

        if not saved.get("sample"):

            for row in saved["items"]:
                old[str(row[7])] = row

    # ทดลองดึงข้อมูล
    for attempt in range(2):

        try:
            rows = collect()
            break

        except HTTPError as err:

            with err:
                minus_one = (
                    err.read(2048).strip() == b"-1"
                )

            if (
                err.code == 403
                and minus_one
                and not attempt
                and not os.getenv("NONCE")
            ):
                print("HTTP 403 กำลังขอ nonce ใหม่")
                continue

            detail = (
                "ตรวจสอบ nonce และลบ NONCE ที่ตั้งค้างไว้"
                if minus_one
                else "ตรวจสอบสิทธิ์และรูปแบบคำขอ"
            )

            raise ValueError(
                f"HTTP {err.code} "
                f"ที่ {urllib.parse.urlsplit(err.url).path} "
                f"{detail}"
            ) from None

    if not rows:
        raise ValueError("ไม่มีข้อมูลใหม่")

    # รวมข้อมูลและป้องกันรายการซ้ำ
    for r in rows:

        t = r["title"]
        key = str(r["id"])

        if not t or not r["id"]:
            raise ValueError("ข้อมูลประกาศไม่ครบ")

        old[key] = [
            t,
            pick(TYPES, r["type"]),
            pick(METHODS, t),
            0,
            iso(r["date"]),
            "",
            r["url"],
            key,
            str(r.get("project") or ""),
            str(r.get("type") or "")
        ]

    # เก็บข้อมูลล่าสุดสูงสุด 3,000 รายการ
    items = sorted(
        old.values(),
        key=lambda x: x[4],
        reverse=True
    )[:3000]

    now = datetime.now(
        timezone(timedelta(hours=7))
    ).strftime("%d/%m/%Y %H:%M")

    payload = json.dumps(
        {
            "sample": False,
            "updated": now,
            "items": items
        },
        ensure_ascii=False
    )

    # เขียนไฟล์เมื่อดึงข้อมูลสำเร็จเท่านั้น
    with NamedTemporaryFile(
        "w",
        dir=FILE.parent,
        delete=False,
        encoding="utf-8"
    ) as temp:

        temp.write(payload)

    Path(temp.name).replace(FILE)

    print("อัปเดตข้อมูลสำเร็จ")
    print("ดึงข้อมูลได้", len(rows), "รายการ")
    print("รวมทั้งหมด", len(items), "รายการ")


if __name__ == "__main__":

    try:
        main()

    except (
        OSError,
        URLError,
        ValueError,
        KeyError,
        IndexError,
        TypeError
    ) as exc:

        sys.exit(
            f"อัปเดตไม่ได้ เก็บ data.json เดิมไว้ • {exc}"
        )
