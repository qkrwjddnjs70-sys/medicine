"""분류 대표 브랜드 카드용 후기 요약 미리 만들기 → web/data/review_digest.json

배포된 /api/reviews(네이버 공식 검색 API → Workers AI 요약, 7일 캐시)를 브랜드마다 한 번씩 불러
카드에 띄울 짧은 요약(분위기 한 줄 + 좋은 점·불편 몇 개)만 모은다. 화면은 이 파일만 읽어서 즉시 보여주고,
'리뷰' 버튼은 지금처럼 실시간 전체 요약을 연다.
  python build_reviews.py          # 월 1회쯤 (브랜드 90개 안팎, 3초 간격)
  python build_reviews.py --missing  # 요약이 비어 있는 브랜드만 다시
  python build_reviews.py --missing --limit 50  # 하루 50개까지만(무료 한도 나눠 쓰기)
  python build_reviews.py --tidy     # 받아 둔 요약을 손질 규칙만 다시 적용
"""
import datetime, json, os, re, sys, time, urllib.parse, urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
JUNK = re.compile(r"[぀-ヿ一-鿿฀-๿Ѐ-ӿ؀-ۿ]")  # AI가 섞는 한자·일본어·태국어·키릴·아랍 문자

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "web", "data", "review_digest.json")
API = "https://medicine.qkrwjddnjs70.workers.dev/api/reviews?q="


# ── 카드에 띄우기 전 손질: 내용 없는 문장·의학적 단정·제형과 안 맞는 말·중복을 뺀다
META = re.compile(r"(에 대한|에 관한|관련(된)?) ?(후기|정보|의견|글|경험|비교)[가이은는을를]? ?(많|있|다양|분분|공유|존재)"
                  r"|^(효과|가격|효능|가격과 효능|효과와 가격|가격과 구매 후기 등|복용 경험과 효과|효과와 부작용|부작용과 효능)[에과와 ]"
                  r"|가격(은|이|대가)? ?(약국|곳|제품)?(마다|에 따라)? ?(다르|다양|천차만별)|가격 비교|공존한다|사용 후기가 많다|구매 후기가 많다|\d[\d,]*원|공유하는 글|에 대해 언급|질문")
SAID = re.compile(r"후기|사용자|사람|다고|라고|평가|경험|언급")  # 전하는 말투인 문장만(사실 단정 문장은 뺌)
RISKY = re.compile(r"임산부|임신|아기|어린이|아이|안전하|위험|성분을 포함|출시되|편의점|약국에서 구매|으로 알려져 있")
BAD_CHIP = re.compile(r"^(부작용|부작용 경험|부작용 우려|부작용 있음|가격|주의 필요|위험할 수 있다|효과 차이|후기가 좀 부정적|복용 방법|가격 차이|가격 다름|용량에 따른 가격 차이|가격이 곳에 따라 다르다|가격 차이 있음|가격 비교 쉬움|직접 비교하기 좋다|단종|품절|품절 현상|과민반응 가능성|부작용은 거의 언급되지 않음|부작용이 있다)$"
                      r"|보다 (낫|좋)|안전|광고|홍보|사용 금지|주의가 필요|위험|감기 약|활명수 느낌|쉽게 찾음|쉽게 구매|구매가 편리")
LIQUID = re.compile(r"액|시럽|패취|패치|스프레이|산$|과립|폼|현탁")


def sentences(t):
    out = []
    for x in re.split(r"(?<=[.!?。])\s+", t or ""):
        x = re.sub(r"^(그러나|하지만|또한|그리고|다만)\s*,?\s*", "", x.strip())
        if x:
            out.append(x if x.endswith((".", "!", "?")) else x + ".")
    return out


# 건강기능식품은 효능 표현 규제가 엄격해서 카드에는 '먹어 본 경험'(크기·맛·냄새·가격)만 남긴다
_SP = os.path.join(ROOT, "web", "data", "supp_cats.json")
SUPP_NAMES = {p["name"] for c in json.load(open(_SP, encoding="utf-8"))["categories"] for p in c["products"]} if os.path.exists(_SP) else set()
EFFECT = re.compile(r"효과|항산화|작용|근육|잠|쾌변|화장실|운동|보충|성분|재료|만들기|정보|긍정|양호|추천|체험단|공유|대부분|완화|증진|흡수|활력|안구|눈 |눈이|간 |간이|뼈|장 |장이|에너지|컨디션|내구성|효능|개선|강화|감소|줄었|좋아졌|나아졌|예방|치료|회복|면역|건강|피로|피곤|뻑뻑|혈행|혈압|혈당|콜레스테롤|변비|배변|다이어트|살|숙면|수면|체감|도움|좋다는"
                    r"|피부|탄력|보습|주름|윤기|손톱|발톱|모발|머리카락|탈모|얼굴|밝아|쥐가|저림|스트레스|관리|케어|소화|속쓰림이 없|일반적인 후기|재구매가 필요|진세노사이드|함유|꾸준|비교 후기|괜찮을까|\?")


def tidy(brand, it):
    sp = brand in SUPP_NAMES
    keep = [s for s in sentences(JUNK.sub("", it.get("overview", ""))) if len(s) >= 8 and SAID.search(s) and not META.search(s) and not RISKY.search(s)
            and not (sp and (EFFECT.search(s) or "다양하게 언급" in s))]
    ov = " ".join(keep[:2]).strip()
    if len(ov) > 95:
        ov = keep[0] if keep and len(keep[0]) <= 95 else ""
    def chips(a, good):
        out = []
        for c in a or []:
            if JUNK.search(c):
                continue
            c = c.strip(" .")
            if not c or len(c) > 16 or BAD_CHIP.search(c) or (sp and EFFECT.search(c)) or any(c[:3] == o[:3] or o in c or c in o for o in out):
                continue
            if LIQUID.search(brand) and re.search(r"알약|삼키기", c):
                continue  # 물약·패치에 '알약이 큼' 같은 엉뚱한 말
            out.append(c)
        return out[:3]
    good = chips(it.get("good"), True)
    bad = [c for c in chips(it.get("bad"), False) if not any(c in g or (c == "졸림" and "졸" in g) for g in good)]
    it.update(overview=ov, good=good, bad=bad)
    return it


def fetch(name):
    with urllib.request.urlopen(urllib.request.Request(API + urllib.parse.quote(name), headers={"User-Agent": "seongbunnote-build"}), timeout=90) as r:
        return json.loads(r.read().decode("utf-8"))


def has_sum(it):  # 앱(reviewLine)과 같은 기준: 한 줄 요약이나 좋았다·아쉬웠다 칩 중 하나라도 있으면 '요약 있음'
    return bool(it.get("overview") or it.get("good") or it.get("bad"))


def main():
    cats = json.load(open(os.path.join(ROOT, "web", "data", "categories.json"), encoding="utf-8"))["categories"]
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {"items": {}}
    only_missing = "--missing" in sys.argv
    if "--tidy" in sys.argv:  # 받아 둔 요약만 다시 손질
        items = old.get("items", {})
        for b, it in items.items():
            if it.get("overview") or it.get("good"):
                tidy(b, it)
        save(items); print("tidied"); return
    items = old.get("items", {})
    brands = [b for c in cats for b in c["brands"]]
    sp = os.path.join(ROOT, "web", "data", "supp_cats.json")  # 건강식품 종류 카드 제품도 같이
    if os.path.exists(sp):
        brands += [p["name"] for c in json.load(open(sp, encoding="utf-8"))["categories"] for p in c["products"]]
    brands = list(dict.fromkeys(brands))
    # 후기 글이 많은(앱에서 '후기 최다'로 보이는) 제품부터 채운다 — 하루 한도로 나눠 채울 때 눈에 띄는 카드가 먼저 차도록
    pop = json.load(open(os.path.join(ROOT, "web", "data", "popularity.json"), encoding="utf-8")).get("counts", {})
    if os.path.exists(sp):
        pop.update({p["name"]: p.get("reviews") or 0 for c in json.load(open(sp, encoding="utf-8"))["categories"] for p in c["products"]})
    # 요약이 안 나온 제품은 'tried' 시각을 남겨 뒤로 보낸다 — 안 그러면 같은 제품이 맨 앞에서 3번 실패해 줄 전체가 멈춘다(2026-11-30 실제 발생)
    brands.sort(key=lambda b: ((items.get(b) or {}).get("tried", ""), -(pop.get(b) or 0)))
    now = datetime.datetime.now().isoformat(timespec="seconds")
    # --limit N: 하루 AI 무료 한도를 사용자 몫으로 남기려고 새로 만든 요약 N개에서 멈춤. 글이 충분한데 요약이 연달아 안 나오면 한도 소진으로 보고 멈춤
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 10**9
    made = fails = 0
    # 요약이 안 나온 제품은 COOL_DAYS 동안 다시 묻지 않는다(2026-11-30 밤: 같은 제품이 맨 앞에서 매번 실패해 회차가 멈춤)
    COOL_DAYS = 7
    for b in brands:
        if made >= limit or fails >= 10:  # 연속 10번 실패(한도 소진 등)일 때만 멈춘다. 실패한 제품은 건너뛰고 다음 제품으로
            print("stop: made", made, "fails", fails, flush=True); break
        if only_missing and has_sum(items.get(b, {})):
            continue
        if only_missing and "--retry-few" not in sys.argv and b in items and 0 < items[b].get("count", 0) < 5:
            continue  # 후기 글이 5개도 안 돼 요약을 안 만드는 제품은 매번 다시 묻지 않음(--retry-few로 다시)
        tried = (items.get(b) or {}).get("tried")
        if only_missing and "--retry-few" not in sys.argv and tried and (datetime.datetime.now() - datetime.datetime.fromisoformat(tried)).days < COOL_DAYS:
            continue
        r = None
        for attempt in range(2):
            try:
                r = fetch(b)
                break
            except Exception as e:
                print("ERR", b, e, flush=True)
                time.sleep(5)
        time.sleep(3)
        if not r or not r.get("summary"):
            print("--", b, "요약 없음", (r or {}).get("count"), flush=True)
            if (r or {}).get("count", 0) >= 5: fails += 1
            else: pass  # 글이 적은 제품은 실패로 세지 않음
            if b not in items:
                items[b] = {"count": (r or {}).get("count", 0)}
            items[b]["tried"] = now
            continue
        s = r["summary"]
        if JUNK.search(s.get("overview", "")):
            s["overview"] = JUNK.sub("", s["overview"]).replace("  ", " ")
        items[b] = tidy(b, {"q": r.get("name"), "count": r.get("count", 0), "ads": r.get("adCount", 0), "overview": s.get("overview", ""),
                    "good": s.get("good", []), "bad": s.get("bad", []) + s.get("side", []), "at": r.get("at")})
        print("OK", b, r.get("count"), s.get("overview", "")[:40], flush=True)
        if has_sum(items[b]): made += 1; fails = 0
        else: items[b]["tried"] = now  # 받았지만 손질하고 나니 남는 내용이 없는 경우
        save(items)
    save(items)
    print("saved", OUT, sum(1 for v in items.values() if has_sum(v)), "/", len(brands))


def save(items):
    data = {"updated": datetime.date.today().isoformat(), "items": items,
            "note": "네이버 블로그·카페 후기 글을 AI가 자동 요약. 효과·안전성 보증 아님, 광고·체험단 글 섞일 수 있음."}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
