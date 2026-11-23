"""분류 대표 브랜드 인기도(네이버 블로그+카페 '후기' 글 수) → web/data/popularity.json

engine.js가 '많이 찾는 브랜드 성분 비교'를 이 값의 내림차순으로 정렬한다.
키: .dev.vars 의 NAVER_CLIENT_ID / NAVER_CLIENT_SECRET (네이버 검색 API).
  python build_popularity.py      # 한 달에 한 번쯤 다시 돌리면 충분
"""
import datetime, json, os, re, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "web", "data", "popularity.json")


def keys():
    env = {}
    for line in open(os.path.join(ROOT, ".dev.vars"), encoding="utf-8"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            env[k] = v.strip('"')
    return env["NAVER_CLIENT_ID"], env["NAVER_CLIENT_SECRET"]


def clean(n):  # src/reviews.js cleanName과 같은 규칙
    n = re.sub(r"\(.*?\)|\[.*?\]", "", n)
    n = re.sub(r"\d+(\.\d+)?\s*(밀리그램|밀리그람|mg|ml|밀리리터|그램)", "", n, flags=re.I)
    return re.sub(r"\d+$", "", n).strip()


FORM = re.compile(r"(내복액|연질캡슐|현탁액|장용정|츄어블정|시럽|캡슐|캅셀|과립)$")


ALIAS = {"대웅우루사연질캡슐": "우루사"}  # 후기에서 실제로 부르는 이름이 정식명과 크게 다를 때


def search_name(b):  # '판콜에스내복액' → '판콜에스' (사람들이 실제로 쓰는 이름)
    if b in ALIAS:
        return ALIAS[b]
    n = clean(b)
    m = FORM.sub("", n)
    return m if len(m) >= 3 else n


def strip_tags(t):
    return re.sub(r"<[^>]+>", "", t or "")


def estimate(cid, sec, kind, name):
    """total은 형태소 단위 느슨한 매칭이라 '그밤엔'처럼 흔한 말이 섞이면 수백만이 된다.
    상위 100건 중 제품명이 실제로 들어간 비율로 total을 보정한 추정 글 수."""
    q = name + " 후기"
    url = f"https://openapi.naver.com/v1/search/{kind}.json?display=100&query={urllib.parse.quote(q)}"
    req = urllib.request.Request(url, headers={"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": sec})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.load(r)
    items = d.get("items", [])
    if not items:
        return 0
    key = name.lower()
    def hit(x):
        t = (strip_tags(x.get("title")) + " " + strip_tags(x.get("description"))).lower()
        return key in t or (len(key) >= 5 and key in t.replace(" ", ""))
    frac = sum(map(hit, items)) / len(items)
    return round(d.get("total", 0) * frac)


def main():
    cid, sec = keys()
    cats = json.load(open(os.path.join(ROOT, "web", "data", "categories.json"), encoding="utf-8"))["categories"]
    counts = {}
    for c in cats:
        for b in c["brands"]:
            n = search_name(b)
            counts[b] = estimate(cid, sec, "blog", n) + estimate(cid, sec, "cafearticle", n)
            time.sleep(0.15)
        print(c["id"], sorted(((counts[b], b) for b in c["brands"]), reverse=True), flush=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.date.today().isoformat(), "basis": "네이버 블로그+카페 '제품명 후기' 검색 글 수 × 상위100건 중 제품명 포함 비율",
                   "counts": counts}, f, ensure_ascii=False, indent=1)
    print("saved", OUT)


if __name__ == "__main__":
    main()
