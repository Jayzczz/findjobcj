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

# Public invitations from the Comptroller General's e-GP RSS feed.
import hashlib
import shutil
import subprocess
import time
import xml.etree.ElementTree as XML

ICT = timezone(timedelta(hours=7))
RSS = 'https://process.gprocurement.go.th/EPROCRssFeedWeb/egpannouncerss.xml?anounceType='
PDF_URL = re.compile(r'https://process5\.gprocurement\.go\.th/egp-template-service/dwnt/view-pdf-file\?templateId=[\da-fA-F]{8}-(?:[\da-fA-F]{4}-){3}[\da-fA-F]{12}')
MONTHS = 'มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม'.split()


def public_bytes(url, limit):
    req = urllib.request.Request(url, headers={'User-Agent': 'FindJobCJ public procurement reader'})
    with urllib.request.urlopen(req, timeout=12) as r:
        if r.geturl() != url:
            raise ValueError('unexpected redirect')
        data = r.read(limit + 1)
        if len(data) > limit:
            raise ValueError('file too large')
        return data


def parse_feed(raw, code):
    if b'<!DOCTYPE' in raw.upper():
        raise ValueError('unsupported XML')
    encoding = 'cp874' if b'874' in raw[:100] else 'utf-8-sig'
    channel = XML.fromstring(raw.decode(encoding)).find('channel')
    if channel is None or not channel.findtext('title'):
        raise ValueError('missing RSS channel')
    result = []
    for it in channel.findall('item')[:20]:
        desc = [s.strip() for s in it.findtext('description','').split(',')]
        title = ' '.join(it.findtext('title','').split())
        url = it.findtext('link','').strip().replace('http://process5.', 'https://process5.')
        day = it.findtext('pubDate','').strip()
        url=url.replace('http://process.gprocurement.go.th/', 'https://process.gprocurement.go.th/')
        classic = urllib.parse.urlsplit(url)
        is_original = (classic.scheme == 'https' and classic.netloc == 'process.gprocurement.go.th'
                       and classic.path == '/egp2procmainWeb/jsp/procsearch.sch'
                       and urllib.parse.parse_qs(classic.query).get('projectId') == [desc[0]]
                       and len(url) <= 900)
        if (not re.fullmatch(r'[0-9]{11}',desc[0]) or len(desc) < 3 or
                not title or len(title)>1600 or not (PDF_URL.fullmatch(url) or is_original) or
                not re.fullmatch(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}',day)):
            continue
        if 'เชิญชวน' not in desc[-1]:
            continue
        if code == 'D0' and ('ยกเลิก' in desc[-1] or 'เปลี่ยนแปลง' in desc[-1]):
            continue
        if code == 'D1' and 'ยกเลิก' not in desc[-1]:
            continue
        if code == 'D2' and 'เปลี่ยนแปลง' not in desc[-1]:
            continue
        uid = '8' + str(int(hashlib.sha256(url.encode()).hexdigest()[:15],16)).zfill(19)
        method = pick(METHODS,desc[1])
        if method == -1 and 'เชิญชวนทั่วไป' in desc[1]:
            method = 4
        result.append(dict(key=desc[0], title=title, date=day, kind=code,
                           method=method, link=url, id=uid))
    return result


def extract_facts(text, published):
    # Never use the reference price, a fee or a guarantee as the project budget.
    out = {}
    text = text.split('\f')[0].translate(str.maketrans('๐๑๒๓๔๕๖๗๘๙','0123456789'))
    agency = re.search(r'^\s*ประกาศ([^\n]{3,160})\n\s*เ',text,re.M)
    if agency:
        out['agency'] = ' '.join(agency[1].split())
    s = re.sub(r'\s+','',text)
    money = r'([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?)บาท'
    for label, pattern in [('ref',r'ราคากลางของงาน.{1,65}?ในการประกวดราคาครั้งนี้เป็นเงินทั้ง(?:สิ้น|สิน้)'),
                           ('budget',r'วงเงินงบประมาณ(?:ที่ได้รับจัดสรร)?(?:จำนวน|เป็นเงิน)?')]:
        matches = re.findall(pattern+money,s)
        if len(matches)==1:
            value = float(matches[0].replace(',',''))
            if 0 < value < 1e12:
                out[label] = value
    dates = re.findall(r'ต้องเสนอราคาทางระบบจัดซื้อจัดจ้างภาครัฐด้วยอิเล็กทรอนิกส์ในวันที่(\d{1,2})([ก-๙]+?)(25\d\d)ระหว่างเวลา(\d{1,2})[.:](\d\d)น\.ถึง(\d{1,2})[.:](\d\d)น\.',s)
    if len(dates)==1:
        d,m,y,h1,n1,h2,n2=dates[0]
        try:
            day=datetime(int(y)-543,MONTHS.index(m)+1,int(d)).date()
            start=datetime(day.year,day.month,day.day,int(h1),int(n1))
            end=datetime(day.year,day.month,day.day,int(h2),int(n2))
            if start < end and 0 <= (day-datetime.fromisoformat(published).date()).days <= 365:
                out.update(due=day.isoformat(), opens=start.strftime('%H:%M'), closes=end.strftime('%H:%M'))
        except ValueError:
            pass
    return out


def read_notice(data):
    if not data.startswith(b'%PDF-'):
        raise ValueError('not PDF')
    task = subprocess.run(['pdftotext','-f','1','-l','1','-layout','-','-'],
                          input=data, capture_output=True, timeout=6, check=True,
                          env={'PATH':os.defpath, 'LANG':'C.UTF-8'})
    return task.stdout.decode('utf-8')


def update_egp(previous):
    now = datetime.now(ICT)
    if 510 <= now.hour*60+now.minute < 1021:
        print('e-GP RSS outside service hours, keeping previous announcements')
        return previous
    records = {x['id']:x for x in previous.get('items',[])}
    changed = False
    updated = previous.get('updated','')
    for code in ('D0','D1','D2'):
        try:
            fresh = parse_feed(public_bytes(RSS+code, 600000),code)
            if not fresh:
                continue
            changed = True
            if code=='D0':
                updated = now.strftime('%d/%m/%Y %H:%M')
            for item in fresh:
                records.setdefault(item['id'],item)
        except (OSError,ValueError,XML.ParseError) as err:
            print('e-GP',code,'unavailable, retained previous records:',type(err).__name__)
    ordered = sorted(records.values(), key=lambda r:r['date'], reverse=True)[:1000]
    if shutil.which('pdftotext'):
        pending = [x for x in ordered if x['kind']=='D0' and not x.get('parsed') and PDF_URL.fullmatch(x['link'])]
        for item in pending[:22]:
            try:
                page = read_notice(public_bytes(item['link'], 3_000_000))
                item.update(extract_facts(page,item['date']))
                item['parsed']=True
                changed=True
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            time.sleep(.35)
    if not changed:
        return previous
    print('e-GP announcements retained:',len(ordered))
    return {'updated':updated,'items':ordered}


def gistda_snapshot(saved):

    old = {}

    if saved and not saved.get('sample'):
        for row in saved['items']:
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

    return {'sample':False,'updated':now,'items':items}


def main():
    saved = json.loads(FILE.read_text(encoding='utf-8')) if FILE.exists() else {}
    old_feed = saved.get('egp',{}) if not saved.get('sample') else {}
    try:
        result = gistda_snapshot(saved)
    except (OSError, URLError, ValueError, KeyError, IndexError, TypeError) as err:
        if saved.get('sample') is not False or not saved.get('items'):
            raise
        print('GISTDA unavailable, retaining old data:',type(err).__name__)
        result = dict(saved)
    try:
        feed = update_egp(old_feed)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        feed = old_feed
    if feed:
        result['egp'] = feed
    if result == saved:
        print('No changes')
        return
    payload = json.dumps(result, ensure_ascii=False)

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
    print("GISTDA",len(result["items"]))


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
