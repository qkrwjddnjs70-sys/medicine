"""분류 대표 브랜드 참고가(발키리 약국 영수증 인증가) → web/data/otc_prices.json

발키리(barkiri.com) 검색 → 상품명이 우리 브랜드와 맞는 상품 페이지 → schema.org AggregateOffer
(lowPrice·highPrice·offerCount=인증 약국 수)를 읽는다. robots.txt상 /search·/products 허용, 1초 간격.
같은 브랜드의 포장이 여러 개면 인증 약국이 가장 많은 포장을 대표로 쓴다.
기존 파일에 손으로 넣은 항목(수면유도제·모발영양)은 그대로 두고, 없는 브랜드만 채운다.
  python build_prices.py            # 한 달에 한 번쯤
"""
import datetime, json, os, re, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "web", "data", "otc_prices.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; seongbunnote/1.0)"}
FORM = r"(이알서방정|서방정|연질캡슐|장용캡슐|경질캡슐|장용정|츄어블정|필름코팅정|발포정|내복액|현탁액|건조시럽|시럽|캡슐|캅셀|과립|에어로졸|분무액|분무제|나잘스프레이|스프레이|패취|패치|정|산|액|폼)"


# 발키리에 같은 이름의 '다른 제품'만 있어 잘못 잡히는 브랜드(2026-11 수동 검수): 탁센400→탁센(나프록센),
# 활명수→활명수1897(한정판), 용각산→용각산쿨
BLOCK = {"탁센400", "활명수", "용각산"}


def get(url):
    time.sleep(1.0)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def sq(s):
    return re.sub(r"\s+", "", s or "").lower()


def keys_for(brand):
    """(정식 이름 키, 짧은 이름 키). '타이레놀정500' → ('타이레놀정500','타이레놀')"""
    full = re.sub(r"\(.*?\)|\[.*?\]", "", brand)
    full = re.sub(r"(\d+(\.\d+)?)\s*(밀리그램|밀리그람|mg)", r"\1", full, flags=re.I)
    stem = re.sub(r"\d+(\.\d+)?\s*(ml|밀리리터|그램|%)?$", "", full, flags=re.I).strip()
    stem = re.sub(FORM + "+$", "", stem) or stem
    stem = re.sub(r"\d+$", "", stem)
    return sq(full), sq(stem)


FORMGROUP = {"정": "정", "필름코팅정": "정", "장용정": "정", "츄어블정": "츄", "발포정": "발포", "서방정": "서방", "이알서방정": "서방",
             "연질캡슐": "캡", "캡슐": "캡", "경질캡슐": "캡", "장용캡슐": "캡", "캅셀": "캡",
             "내복액": "액", "액": "액", "시럽": "액", "현탁액": "액", "건조시럽": "가루", "과립": "가루", "산": "가루",
             "패취": "패치", "패치": "패치", "스프레이": "분무", "나잘스프레이": "분무", "분무액": "분무", "분무제": "분무", "에어로졸": "분무", "폼": "폼"}


def form_of(s):
    """이름에서 처음 나오는 제형 낱말의 계열. 없으면 None"""
    m = re.search(FORM, s)
    return FORMGROUP.get(m.group(1)) if m else None


def matches(alt, full, stem):
    a = sq(alt)
    mine = form_of(full[len(stem):])  # 우리 브랜드 이름에 적힌 제형(없으면 None)
    theirs = form_of(a[len(stem):]) if a.startswith(stem) else None
    if mine and theirs and mine != theirs:  # '낙센정' vs '낙센 연질캡슐', '키미테정' vs '키미테 패취'
        return 0
    if a.startswith(full) and len(a) > len(full) and not re.match(FORM + r"|\d|ml|mg", a[len(full):]) and not mine:
        return 0  # '활명수' 뒤에 '유액'처럼 다른 낱말이 붙은 다른 제품
    if a.startswith(full):
        return 2
    if a.startswith(stem):
        rest = a[len(stem):]
        # 짧은 이름 뒤가 제형·숫자(포장)·끝이면 같은 제품, 다른 글자면 다른 제품('판콜에스'≠'판콜에스나잘')
        if not rest or re.match(FORM, rest) or re.match(r"\d", rest):
            if re.match(r"\d+(시간|세|이지|플러스|프로)", rest):  # '타이레놀8시간' 같은 다른 제품
                return 0
            return 1
    return 0


def offer(pid):
    h = get(f"https://barkiri.com/products/{pid}")
    # 1순위: 페이지에 실린 가격 통계(전국 약국 등록가 개수·최저·최고·평균)
    m = re.search(r'productName\\?":\\?"([^"\\]*)[\s\S]{0,300}?priceStatistics\\?":\{[^}]*?totalCount\\?":(\d+),\\?"minPrice\\?":(\d+),\\?"maxPrice\\?":(\d+),\\?"avgPrice\\?":(\d+)', h)
    if m:
        return {"bname": m.group(1), "n": int(m.group(2)), "low": int(m.group(3)), "high": int(m.group(4)),
                "avg": int(m.group(5)), "url": f"https://barkiri.com/products/{pid}"}
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        if d.get("@type") == "Product" and d.get("offers"):
            o = d["offers"]
            return {"bname": d.get("name", ""), "low": o.get("lowPrice") or o.get("price"),
                    "high": o.get("highPrice") or o.get("price"), "n": o.get("offerCount") or 0,
                    "url": f"https://barkiri.com/products/{pid}"}
    return None


def pack_of(bname):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|mL|g)\s*(\d+)\s*(병|포|개)", bname)
    if m:
        return f"{m.group(1)}{m.group(2)}×{m.group(3)}{m.group(4)}", int(m.group(3)), m.group(4)
    m = re.search(r"(\d+)\s*(?:연질|장용|경질)?(정|캡슐|포|병|매|개|앰플|바이알)", bname)
    if m:
        return f"{m.group(1)}{m.group(2)}", int(m.group(1)), m.group(2)
    return "", 0, ""


def lookup(brand):
    full, stem = keys_for(brand)
    if len(stem) < 2:
        return None
    h = get("https://barkiri.com/search?term=" + urllib.parse.quote(stem))
    seen, cands = set(), []
    for pid, alt in re.findall(r'href="/products/(p\d+)"[\s\S]*?<img alt="([^"]*)"', h):
        if pid in seen:
            continue
        seen.add(pid)
        sc = matches(alt, full, stem)
        if sc:
            cands.append((sc, pid, alt))
    if not cands:
        return None
    best = max(c[0] for c in cands)
    offers = [o for sc, pid, alt in cands[:5] if sc == best for o in [offer(pid)] if o and o["low"] and o["n"] > 0]
    if not offers:
        return None
    return max(offers, key=lambda o: (o["n"], -o["low"]))


def main():
    cats = json.load(open(os.path.join(ROOT, "web", "data", "categories.json"), encoding="utf-8"))["categories"]
    data = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {"categories": {}}
    have = {sq(re.sub(FORM + "+$", "", p["name"])) for c in data["categories"].values() for p in c.get("products", [])}
    today = datetime.date.today().strftime("%Y-%m")
    for c in cats:
        bucket = data["categories"].setdefault(c["title"], {"about": "", "products": []})
        for b in c["brands"]:
            if b in BLOCK or sq(re.sub(FORM + "+$", "", b)) in have or any(p["name"] == b for p in bucket["products"]):
                continue
            try:
                o = lookup(b)
            except Exception as e:
                print("ERR", b, e, flush=True)
                continue
            if not o:
                print("--", b, "발키리에 없음", flush=True)
                continue
            pack, cnt, unit = pack_of(o["bname"])
            mid = o.get("avg") or (o["low"] + o["high"]) / 2
            per = f"{unit}당 약 {round(mid / cnt):,}원" if cnt and unit in ("정", "캡슐", "포", "병", "매") else ""
            note = f"참고가 {o['low']:,}~{o['high']:,}원/{pack or '포장'}" + (f" → 1{per}" if per else "") + f". 약국 {o['n']}곳 등록가"
            price = {"min": o["low"], "max": o["high"]}
            if o.get("avg"):
                price["avg"] = o["avg"]
            bucket["products"].append({
                "name": b, "barkiri_name": o["bname"], "category": c["title"], "pack": pack,
                "price_krw": price, "pharmacies": o["n"],
                "price_source": o["url"], "price_date": today, "unit_price_note": note, "auto": True})
            print("OK", b, "→", o["bname"], o["low"], o["high"], o["n"], flush=True)
    data["updated"] = today
    data.setdefault("price_disclaimer", "가격은 모두 '참고가'. 일반의약품은 약국 자율가격이라 약국마다 다름. 출처는 발키리(barkiri.com) 영수증 인증 약국 판매가.")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("saved", OUT)


if __name__ == "__main__":
    main()
