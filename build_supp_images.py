"""건강기능식품 제품 사진 → web/img/supp/{신고번호}.webp (+ supp_cats.json의 img 칸)

네이버 이미지 검색 API에서 제품명으로 찾아, 네이버 쇼핑 상품 사진(shop-phinf) 중 상품명이 우리 제품명과
가장 잘 겹치는 것(세트·묶음 표기가 적은 것 우선)을 240px webp 썸네일로 저장. 이미 받은 신고번호는 건너뜀(재개 가능).
키: .dev.vars 의 NAVER_CLIENT_ID / NAVER_CLIENT_SECRET.
  python build_supp_images.py          # 사진 없는 제품만
  python build_supp_images.py --force  # 전부 다시
"""
import io, json, os, re, sys, time, urllib.parse, urllib.request
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
CATS = os.path.join(ROOT, "web", "data", "supp_cats.json")
IMG_DIR = os.path.join(ROOT, "web", "img", "supp")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def keys():
    env = {}
    for line in open(os.path.join(ROOT, ".dev.vars"), encoding="utf-8"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            env[k] = v.strip('"')
    return env["NAVER_CLIENT_ID"], env["NAVER_CLIENT_SECRET"]


def norm(t):
    return re.sub(r"[\s\-_·,/+&()\[\]]", "", re.sub(r"<[^>]+>", "", t)).lower()


def tokens(name):
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", name)
    return [w.lower() for w in re.split(r"[\s/+,·]+", t) if len(w) >= 2]


SHOP_HOST = re.compile(r"^(shop1\.phinf\.naver\.net|shop-phinf\.pstatic\.net|shopping\.phinf\.naver\.net)$")
BUNDLE = re.compile(r"세트|선물|쇼핑백|증정|\d\s*[xX×]|[xX×]\s*\d|\d+\s*(개|박스|통|병)|1\+1")


def shop(cid, sec, q):  # 네이버 쇼핑 검색 API는 이 키로 막혀 있어(SE05) 이미지 검색에서 쇼핑 사진만 고른다
    u = "https://openapi.naver.com/v1/search/image?display=40&filter=large&query=" + urllib.parse.quote(q)
    r = urllib.request.Request(u, headers={"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": sec})
    items = json.load(urllib.request.urlopen(r, timeout=15)).get("items", [])
    return [{"title": re.sub(r"\s*:\s*[^:]*$", "", it["title"]), "image": it["link"]} for it in items
            if SHOP_HOST.match(urllib.parse.urlparse(it["link"]).netloc)]


# 제품명에 없는데 상품명에 있으면 다른 제품일 가능성이 큰 말(키즈판·젤리판·다른 라인업 등)
OTHER = ["키즈", "어린이", "젤리", "구미", "마스크", "팩", "프로틴", "단백질", "세라마이드", "플러스", "플래티넘",
         "멀티팩", "골드", "맥스", "듀얼", "트리플", "이지", "스틱", "액상", "레티놀", "제로", "업", "셀", "츄어블"]


def extras(title, name, company):
    """상품명 낱말 중 제품명·제조사·수량 표기가 아닌 것의 개수(적을수록 같은 제품)"""
    n, co = norm(name), norm(company or "")
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", re.sub(r"<[^>]+>", "", title))
    cnt = 0
    for w in re.split(r"[\s,/+]+", t):
        w2 = norm(w)
        if len(w2) < 2 or re.search(r"\d", w2) or w2 in n or w2 in co or (co[:3] and w2.startswith(co[:3])):
            continue
        cnt += 1
    return cnt


# 눈으로 확인해 보니 1순위 사진이 사람(모델·연예인)·성분표·광고 문구라서 다음 후보를 쓰는 제품: 신고번호 → 건너뛸 개수
# (초상권 문제를 피하려고 사람 얼굴이 나온 사진은 쓰지 않는다)
SKIP_IMG = {"20040020016655": 1, "20040017030164": 1, "20190009483591": 1, "20040017010233": 3,
            "200400200082651": 2, "20130020024499": 1, "20040016037299": 1}


def pick(items, name, brand, company="", skip=0):
    tk = tokens(name)
    n = norm(name)
    cands = []
    for it in items:
        title = norm(it.get("title", ""))
        if brand and norm(brand) not in title:
            continue
        if any(w in title and w not in n for w in OTHER):
            continue
        score = sum(1 for w in tk if norm(w) in title) / max(1, len(tk))
        if score < 0.75:
            continue
        rank = (score, -extras(it["title"], name, company), -bool(BUNDLE.search(it["title"])))
        if all(c[1]["image"] != it["image"] for c in cands):
            cands.append((rank, it))
    cands.sort(key=lambda c: c[0], reverse=True)
    return cands[skip][1] if len(cands) > skip else None


def fetch_img(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA})
    im = Image.open(io.BytesIO(urllib.request.urlopen(r, timeout=20).read())).convert("RGB")
    im.thumbnail((240, 240))
    out = io.BytesIO()
    im.save(out, "WEBP", quality=74, method=6)
    return out.getvalue()


def main():
    cid, sec = keys()
    os.makedirs(IMG_DIR, exist_ok=True)
    d = json.load(open(CATS, encoding="utf-8"))
    force = "--force" in sys.argv
    got = miss = 0
    for c in d["categories"]:
        for p in c["products"]:
            path = os.path.join(IMG_DIR, p["report_no"] + ".webp")
            if os.path.exists(path) and not force:
                p["img"] = "img/supp/" + p["report_no"] + ".webp"
                continue
            it = None
            try:
                it = pick(shop(cid, sec, p["name"]), p["name"], p.get("brand"), p.get("company"), SKIP_IMG.get(p["report_no"], 0))
                time.sleep(0.5)
                if not it:  # 괄호·숫자 꼬리를 뗀 이름으로 한 번 더
                    short = re.sub(r"\(.*?\)|\d+(정|캡슐|포|박스|개월).*$", "", p["name"]).strip()
                    if short and short != p["name"]:
                        it = pick(shop(cid, sec, short), short, p.get("brand"), p.get("company"), SKIP_IMG.get(p["report_no"], 0))
                        time.sleep(0.5)
                if it and it.get("image"):
                    open(path, "wb").write(fetch_img(it["image"]))
                    p["img"] = "img/supp/" + p["report_no"] + ".webp"
                    got += 1
                    print("OK  ", c["id"], p["name"], "<-", re.sub(r"<[^>]+>", "", it["title"])[:60])
                    continue
            except Exception as e:
                print("ERR ", p["name"], e)
            p.pop("img", None)
            miss += 1
            print("MISS", c["id"], p["name"])
    json.dump(d, open(CATS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"saved: new {got}, miss {miss}")


if __name__ == "__main__":
    main()
