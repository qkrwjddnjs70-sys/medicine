"""의약품안전나라(nedrug.mfds.go.kr) 검색 스크레이퍼 — 프로토타입 전용.

출시 전에는 공공데이터포털 '식품의약품안전처_의약품 제품 허가정보' 공식 API로 교체할 것.
"""
import html
import json
import os
import re
import time
import hashlib
import urllib.parse
import urllib.request

BASE = "https://nedrug.mfds.go.kr"
CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)
UA = "Mozilla/5.0 (prototype; health-compare)"


def _get(url, ttl=86400, cache=True):
    key = hashlib.md5(url.encode()).hexdigest()
    path = os.path.join(CACHE_DIR, key + ".html")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, encoding="utf-8") as f:
            return f.read()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode("utf-8", "replace")
    if cache:
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
    return body


def _clean(s):
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(re.sub(r"\s+", " ", s)).strip()


def _parse_rows(page):
    i = page.find("<tbody")
    j = page.find("</tbody>", i)
    if i < 0:
        return []
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", page[i:j], re.S):
        rec = {}
        for label, val in re.findall(
            r'<span class="s-th">([^<]*)</span>\s*(.*?)</td>', tr, re.S
        ):
            rec[_clean(label)] = _clean(val)
        seq = re.search(r"itemSeq=(\d+)", tr)
        if seq:
            rec["itemSeq"] = seq.group(1)
            rows.append(rec)
    return rows


def strength_from_name(name):
    """제품명에서 함량(mg) 추출. 예: '타이레놀정500밀리그람' → 500"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(밀리그람|밀리그램|mg|㎎)", name, re.I)
    if m:
        return float(m.group(1))
    return None


def _norm(rec):
    name = re.sub(r"\(수출명[^)]*\)", "", rec.get("제품명", ""))
    return {
        "seq": rec.get("itemSeq"),
        "name": name,
        "company": rec.get("업체명", ""),
        "otc": rec.get("전문의약품", ""),  # '일반의약품' / '전문의약품'
        "status": rec.get("취소/취하구분", ""),
        "ingredients_en": rec.get("주성분영문명", ""),
        "atc": rec.get("ATC코드", ""),
        "permit_date": rec.get("허가일", ""),
        "strength_mg": strength_from_name(name),
    }


def detail(seq, cache=True):
    """상세: 성분코드별 함량, 기준단위(1정 중 등), 용법 문구."""
    url = f"{BASE}/pbp/CCBBB01/getItemDetail?itemSeq={seq}"
    req_page = _get_ref(url, cache)
    ingr, seen, basis = [], set(), ""
    for o in re.findall(r'var \w+ = (\{"dataSetRowTypeValue".*?\});', req_page):
        try:
            d = json.loads(o)
        except ValueError:
            continue
        if d.get("ingrTotqy") is None or not d.get("ingrName"):
            continue
        key = (d.get("ingrCode"), d.get("ingrName"))
        if key in seen:
            continue
        seen.add(key)
        basis = basis or (d.get("totqyCont") or "").split(" - ")[0].rstrip("- ").strip()
        try:
            amt = float(str(d["ingrTotqy"]).replace(",", ""))
        except ValueError:
            continue
        unit = d.get("ingrUnitName") or ""
        ingr.append({
            "code": d.get("ingrCode"),
            "name": d.get("ingrName"),
            "amount": amt,
            "unit": unit,
            "mg": _to_mg(amt, unit),
        })
    text = _clean(req_page)
    dosage = None
    m = re.search(r"(?:성인|만\s*1[25]세\s*이상)[^。.]{0,25}?1회\s*(\d+(?:\.\d+)?)\s*(?:~\s*(\d+(?:\.\d+)?)\s*)?(정|캡슐|병|포|환|mL|밀리리터)[^。.]{0,25}?1일\s*(\d+)\s*(?:~\s*(\d+)\s*)?회", text)
    if m:
        dosage = {
            "per_dose": float(m.group(2) or m.group(1)),
            "form": m.group(3),
            "times_max": int(m.group(5) or m.group(4)),
            "text": m.group(0)[:80],
        }
    return {"seq": seq, "basis": basis, "ingredients": ingr, "dosage": dosage,
            "url": url}


def _to_mg(amt, unit):
    u = unit.replace(" ", "")
    if u in ("밀리그램", "밀리그람", "mg"):
        return amt
    if u in ("그램", "그람", "g"):
        return amt * 1000
    if u in ("마이크로그램", "μg", "㎍", "mcg"):
        return amt / 1000
    return None


def _get_ref(url, cache=True):
    key = hashlib.md5(url.encode()).hexdigest()
    path = os.path.join(CACHE_DIR, key + ".html")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 7 * 86400:
        with open(path, encoding="utf-8") as f:
            return f.read()
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120",
        "Referer": BASE + "/searchDrug"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode("utf-8", "replace")
    if cache:
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
    return body


def search(item_name=None, ingr=None, otc_only=False, pages=1):
    params = {"searchYn": "true"}
    if item_name:
        params["itemName"] = item_name
    if ingr:
        params["ingrName1"] = ingr
    if otc_only:
        params["etcOtcCode"] = "01"  # 01=일반, 02=전문
    out = []
    for p in range(1, pages + 1):
        params["page"] = str(p)
        url = BASE + "/searchDrug?" + urllib.parse.urlencode(params)
        rows = _parse_rows(_get(url))
        if not rows:
            break
        out.extend(_norm(r) for r in rows)
    return out


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "타이레놀"
    for r in search(item_name=q)[:4]:
        print(json.dumps(r, ensure_ascii=False))
