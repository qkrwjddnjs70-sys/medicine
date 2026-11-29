"""전문의약품(처방약) 성분·효능·용법 채우기 — 식약처 '의약품 제품 허가정보' 공식 API(DrugPrdtPrmsnInfoService08).

python build_rx.py           # 허가 상세 전체 수집(100개씩, 중단돼도 이어서) → data/build/prmsn_dtl.jsonl
python build_rx.py --pack    # drugs.json 처방약에 성분(i)·기준(b) 넣고, 효능·용법·같은 성분 약은 web/data/rx/<앞6자리>.json 조각으로
                             # (앱 상세 화면과 서버 생성 /rx/<품목코드> 페이지가 이 조각을 읽음)

키: .dev.vars 의 DATA_GO_KR_KEY (공공데이터포털 일반 인증키, Decoding). 이 API 활용신청 필요(2026-11-29 승인).
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from engine import form_of

ROOT = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(ROOT, "data", "build")
RAW = os.path.join(BUILD, "prmsn_dtl.jsonl")
DRUGS = os.path.join(ROOT, "web", "data", "drugs.json")
RXDIR = os.path.join(ROOT, "web", "data", "rx")
API = "https://apis.data.go.kr/1471000/DrugPrdtPrmsnInfoService08/getDrugPrdtPrmsnDtlInq08"
ROWS = 100


def key():
    for line in open(os.path.join(ROOT, ".dev.vars"), encoding="utf-8"):
        if line.startswith("DATA_GO_KR_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".dev.vars 에 DATA_GO_KR_KEY 가 없어요")


def doc_text(x, cap):
    """허가 문서 XML(<DOC><ARTICLE title><PARAGRAPH>) → 줄 단위 글. 표·태그는 걷어냄."""
    if not x or x == "None":
        return ""
    out = []
    for m in re.finditer(r'<ARTICLE title="([^"]*)"|<!\[CDATA\[(.*?)\]\]>', x, re.S):
        t = m.group(1) if m.group(1) is not None else m.group(2)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            out.append(t)
    s = "\n".join(out)
    return s[:cap] + ("…" if len(s) > cap else "")


def fetch(page, k):
    u = API + "?" + urllib.parse.urlencode({"serviceKey": k, "type": "json", "numOfRows": ROWS, "pageNo": page})
    for attempt in range(4):
        try:
            r = json.loads(urllib.request.urlopen(u, timeout=120).read().decode("utf-8", "ignore"))
            b = r.get("body", r)
            it = b.get("items") or []
            return int(b.get("totalCount") or 0), (it if isinstance(it, list) else it.get("item", []))
        except Exception as e:  # noqa: BLE001
            print("  retry", page, e, flush=True)
            time.sleep(5 + attempt * 10)
    return None, None


def collect():
    os.makedirs(BUILD, exist_ok=True)
    done = set()
    if os.path.exists(RAW):
        for line in open(RAW, encoding="utf-8"):
            try:
                done.add(json.loads(line)["_page"])
            except ValueError:
                pass
    k = key()
    pages = (42709 + ROWS - 1) // ROWS
    print("pages", pages, "done", len(done), flush=True)
    with open(RAW, "a", encoding="utf-8") as f:
        for p in range(1, pages + 1):
            if p in done:
                continue
            total, items = fetch(p, k)
            if items is None:
                print("  page fail", p, flush=True)
                continue
            if total:
                pages = max(pages, (total + ROWS - 1) // ROWS)
            for x in items:
                f.write(json.dumps({
                    "_page": p, "s": x.get("ITEM_SEQ"), "n": x.get("ITEM_NAME"), "c": x.get("ENTP_NAME"),
                    "otc": x.get("ETC_OTC_CODE"), "cancel": x.get("CANCEL_NAME"), "mat": x.get("MATERIAL_NAME"),
                    "main": x.get("MAIN_ITEM_INGR"), "atc": x.get("ATC_CODE"), "chart": x.get("CHART"),
                    "ee": doc_text(x.get("EE_DOC_DATA"), 1500), "ud": doc_text(x.get("UD_DOC_DATA"), 1500),
                    "nb": doc_text(x.get("NB_DOC_DATA"), 4000), "kind": x.get("MAKE_MATERIAL_FLAG"),
                }, ensure_ascii=False) + "\n")
            f.flush()
            if p % 20 == 0:
                print("page", p, "/", pages, flush=True)
            time.sleep(0.3)
    print("collected", flush=True)


def to_mg(amt, unit):
    u = (unit or "").replace(" ", "")
    if u in ("밀리그램", "밀리그람", "mg"):
        return amt
    if u in ("그램", "그람", "g"):
        return amt * 1000
    if u in ("마이크로그램", "μg", "㎍", "mcg"):
        return amt / 1000
    return None


def parse_material(mat, main):
    """'총량 : 1정 중|성분명 : X|분량 : 0.025|단위 : 밀리그램|규격 : JP|성분정보 :;총량 : …' → 기준, [[코드,이름,mg]]"""
    codes = dict((n.strip(), c) for c, n in re.findall(r"\[(M\d+)\]([^|\[]+)", main or ""))
    basis, out = "", []
    for blk in re.split(r";(?=\s*총량)", mat or ""):
        f = dict((a.strip(), b.strip()) for a, b in (p.split(":", 1) for p in blk.split("|") if ":" in p))
        if not f.get("성분명"):
            continue
        basis = basis or f.get("총량", "")
        try:
            amt = float(f.get("분량", ""))
        except ValueError:
            amt = None
        name = f["성분명"]
        unit = f.get("단위", "")
        mg = to_mg(amt, unit) if amt is not None else None
        row = [codes.get(name, ""), name, mg]
        if unit not in ("밀리그램", "밀리그람") and amt is not None:  # mg가 아닌 단위는 원래 양·단위도 같이(화면 표시용)
            row += [amt, unit]
        out.append(row)
    return basis, out


def pack():
    raw = {}
    for line in open(RAW, encoding="utf-8"):
        try:
            x = json.loads(line)
        except ValueError:
            continue
        raw[x["s"]] = x
    D = json.load(open(DRUGS, encoding="utf-8"))
    n = 0
    shards = {}
    for it in D["items"]:
        x = raw.get(it["s"])
        if not x or it["o"]:
            continue
        basis, ingr = parse_material(x.get("mat"), x.get("main"))
        if ingr:
            it["i"], it["b"] = ingr, basis
            n += 1
        f = form_of(it["n"])
        base = it["n"].split("(")[0]
        if f == "정" and not re.search(r"정(\d|$|[^가-힣])", base):  # 이름에 '정'이 없는데 기본값 '정'이 붙은 것 → 허가 기준 단위로
            bs = it.get("b", "")
            f = ("정" if re.search(r"\d*\s*정", bs) else "캡슐" if "캡슐" in bs else "가루·과립" if re.search(r"포|그램|g", bs)
                 else "주사제" if re.search(r"앰플|바이알|프리필드|주사", bs) else "기타")
        it["f"] = f
        if x.get("atc") and x["atc"] != "None" and (not it.get("a") or it["a"] == "-"):
            it["a"] = x["atc"]
    # 같은 성분·같은 함량·같은 제형 묶음(처방약 페이지의 '성분이 같은 약' 목록용, 앱 engine.same과 같은 기준)
    ens = lambda e: "/".join(sorted(s.strip().lower() for s in (e or "").split("/") if s.strip()))
    groups = {}
    for it in D["items"]:
        if it.get("i") and not re.search("수출용", it["n"]):
            groups.setdefault((ens(it.get("e")), it.get("f")), []).append(it)  # 함량은 아래에서 ±0.01mg로 비교(앱과 같은 기준)
    for it in D["items"]:
        x = raw.get(it["s"])
        if not x or it["o"] or re.search("수출용", it["n"]):
            continue
        # 주의사항(nb) 원문은 너무 길어(전체 190MB+) 싣지 않고 의약품안전나라 원문 링크로. 용법은 800자까지
        doc = {k: x[k] for k in ("ee", "ud", "chart") if x.get(k) and x[k] != "None"}
        if len(doc.get("ud", "")) > 800:
            doc["ud"] = doc["ud"][:800] + "…"
        if len(doc.get("ee", "")) > 800:
            doc["ee"] = doc["ee"][:800] + "…"
        cl = lambda n: re.sub(r"\(.*?\)|\[.*?\]", "", n).strip()
        mg = it["i"][0][2] if it.get("i") else None
        g = [y for y in groups.get((ens(it.get("e")), it.get("f")), []) if y["s"] != it["s"] and mg is not None
             and y["i"][0][2] is not None and abs(y["i"][0][2] - mg) < 0.01] if it.get("i") else []
        g.sort(key=lambda y: (y["o"], y["n"]))
        doc.update({"n": it["n"], "c": it["c"], "f": it.get("f"), "a": it.get("a"), "b": it.get("b", ""), "i": it.get("i", []),
                    "sm": [[y["s"], cl(y["n"]), y["o"]] for y in g[:12]], "st": len(g)})
        shards.setdefault(it["s"][:6], {})[it["s"]] = doc  # 앞 6자리 조각: 서버가 페이지 만들 때 작게 읽도록
    json.dump(D, open(DRUGS, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    os.makedirs(RXDIR, exist_ok=True)
    for f in os.listdir(RXDIR):
        os.remove(os.path.join(RXDIR, f))
    for k, v in shards.items():
        json.dump(v, open(os.path.join(RXDIR, k + ".json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("rx with ingredients", n, "shards", len(shards), "drugs.json", round(os.path.getsize(DRUGS) / 1e6, 1), "MB")


if __name__ == "__main__":
    if "--pack" not in sys.argv:
        collect()
    else:
        pack()
