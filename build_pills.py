"""의약품 낱알식별 정보 → web/data/pills.json (화면의 '낱알로 찾기'가 읽는다)

출처: 식약처 의약품 낱알식별 정보 OpenAPI (data.go.kr 15057639, MdcinGrnIdntfcInfoService03)
키: .dev.vars 의 DATA_GO_KR_KEY (공공데이터포털 일반 인증키, Decoding)
  python build_pills.py
용량을 줄이려고 열 이름은 한 번만 쓰고(cols), 모양·색·제형·분류는 번호표(dict)로 바꿔 저장한다.
"""
import datetime, json, os, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "web", "data", "pills.json")
API = "https://apis.data.go.kr/1471000/MdcinGrnIdntfcInfoService03/getMdcinGrnIdntfcInfoList03"
IMG = "https://nedrug.mfds.go.kr/pbp/cmn/itemImageDownload/"


def key():
    for line in open(os.path.join(ROOT, ".dev.vars"), encoding="utf-8"):
        if line.startswith("DATA_GO_KR_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit(".dev.vars 에 DATA_GO_KR_KEY 가 없어요")


def page(k, n, rows=100):
    u = API + "?" + urllib.parse.urlencode({"serviceKey": k, "type": "json", "numOfRows": rows, "pageNo": n})
    for i in range(4):
        try:
            d = json.load(urllib.request.urlopen(u, timeout=40))
            return d["body"].get("items") or [], int(d["body"]["totalCount"])
        except Exception as e:
            print("retry", n, type(e).__name__, flush=True)
            time.sleep(3 + i * 5)
    raise SystemExit(f"page {n} 실패")


def s(v):
    return (v or "").strip()


def main():
    k = key()
    items, total = page(k, 1)
    n = 1
    while len(items) < total:
        n += 1
        got, _ = page(k, n)
        if not got:
            break
        items += got
        if n % 20 == 0:
            print(len(items), "/", total, flush=True)
        time.sleep(0.2)
    dicts = {"shape": [], "color": [], "form": [], "cls": []}

    def code(kind, v):
        v = s(v)
        if not v:
            return -1
        a = dicts[kind]
        if v not in a:
            a.append(v)
        return a.index(v)

    rows, seen = [], set()
    for it in items:
        seq = s(it.get("ITEM_SEQ"))
        img = s(it.get("ITEM_IMAGE"))
        keyp = (seq, s(it.get("PRINT_FRONT")), s(it.get("PRINT_BACK")), s(it.get("COLOR_CLASS1")))
        if not seq or keyp in seen:
            continue
        seen.add(keyp)
        rows.append([
            seq, s(it.get("ITEM_NAME")), s(it.get("ENTP_NAME")),
            code("shape", it.get("DRUG_SHAPE")), code("color", it.get("COLOR_CLASS1")), code("color", it.get("COLOR_CLASS2")),
            s(it.get("PRINT_FRONT")), s(it.get("PRINT_BACK")),
            s(it.get("LINE_FRONT")), s(it.get("LINE_BACK")),
            code("form", it.get("FORM_CODE_NAME")), code("cls", it.get("CLASS_NAME")),
            1 if s(it.get("ETC_OTC_NAME")) == "일반의약품" else 0,
            img[len(IMG):] if img.startswith(IMG) else img,
            s(it.get("LENG_LONG")), s(it.get("LENG_SHORT")),
            s(it.get("MARK_CODE_FRONT_ANAL")) or s(it.get("MARK_CODE_FRONT")), s(it.get("MARK_CODE_BACK_ANAL")) or s(it.get("MARK_CODE_BACK")),
        ])
    out = {"updated": datetime.date.today().isoformat(), "img": IMG,
           "basis": "식품의약품안전처 의약품 낱알식별 정보(공공데이터포털 15057639)",
           "cols": ["seq", "name", "company", "shape", "color1", "color2", "print_f", "print_b", "line_f", "line_b",
                    "form", "cls", "otc", "img", "long", "short", "mark_f", "mark_b"],
           **dicts, "rows": rows}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("saved", len(rows), "rows,", os.path.getsize(OUT) // 1024, "KB")
    for kind, a in dicts.items():
        print(kind, len(a), a[:30])


if __name__ == "__main__":
    main()
