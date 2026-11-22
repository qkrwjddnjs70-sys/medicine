"""정적 의약품 DB 빌더 → web/data/drugs.json (Cloudflare Pages에서 그대로 서빙).

python build_db.py          # 이어서 수집(중단돼도 체크포인트에서 재개)
python build_db.py --pack   # 수집분만으로 drugs.json 재생성

1) 일반의약품(정상·완제) 목록 + 품목별 상세(성분코드·함량·기준단위·용법)
2) 전문의약품(정상) 목록만 — 약·영양제 궁합(ATC) 매칭용
프로토타입 전용: 출시 전 공공데이터포털 '의약품 제품 허가정보' 공식 API로 교체.
"""
import json
import os
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import nedrug
from engine import form_of

ROOT = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(ROOT, "data", "build")
OUT = os.path.join(ROOT, "web", "data", "drugs.json")
os.makedirs(BUILD, exist_ok=True)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
WORKERS = 3


def _jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        out = []
        for x in f:
            try:
                out.append(json.loads(x))
            except ValueError:  # 수집 중 마지막 줄이 덜 써진 경우
                pass
        return out


def _list_page(otc, page):
    params = {"searchYn": "true", "etcOtcCode": otc, "cancelCode": "0",
              "makeMaterialGb": "01", "page": str(page)}
    url = nedrug.BASE + "/searchDrug?" + urllib.parse.urlencode(params)
    err = None
    for attempt in range(4):
        try:
            return [nedrug._norm(r) for r in nedrug._parse_rows(nedrug._get(url, ttl=0, cache=False))]
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 + attempt * 3)
    print("  page fail", otc, page, err, flush=True)
    return None


def collect_list(otc, name):
    path = os.path.join(BUILD, f"list_{name}.jsonl")
    done_pages = {r["_page"] for r in _jsonl(path)}
    page, empty = 1, 0
    with open(path, "a", encoding="utf-8") as f, ThreadPoolExecutor(WORKERS) as ex:
        while empty == 0 and page <= 5000:
            batch = [p for p in range(page, page + 30) if p not in done_pages]
            for p, rows in zip(batch, ex.map(lambda p: _list_page(otc, p), batch)):
                if rows == []:
                    empty += 1
                    continue
                for r in rows or []:
                    r["_page"] = p
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            page += 30
            print(f"  {name} list ~page {page}", flush=True)


def collect_details():
    rows = {r["seq"]: r for r in _jsonl(os.path.join(BUILD, "list_otc.jsonl"))}
    path = os.path.join(BUILD, "detail_otc.jsonl")
    done = {d["seq"] for d in _jsonl(path)}
    todo = [s for s in rows if s not in done]
    print(f"  details todo {len(todo)} / {len(rows)}", flush=True)

    def one(seq):
        for attempt in range(4):
            try:
                return nedrug.detail(seq, cache=False)
            except Exception:  # noqa: BLE001
                time.sleep(2 + attempt * 3)
        return None

    with open(path, "a", encoding="utf-8") as f, ThreadPoolExecutor(WORKERS) as ex:
        for i, d in enumerate(ex.map(one, todo), 1):
            if d:
                d.pop("url", None)
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
            if i % 200 == 0:
                f.flush()
                print(f"  details {i}/{len(todo)}", flush=True)


def pack():
    otc = {r["seq"]: r for r in _jsonl(os.path.join(BUILD, "list_otc.jsonl"))}
    det = {d["seq"]: d for d in _jsonl(os.path.join(BUILD, "detail_otc.jsonl"))}
    rx = {r["seq"]: r for r in _jsonl(os.path.join(BUILD, "list_rx.jsonl"))}
    items = []
    for seq, r in otc.items():
        d = det.get(seq) or {}
        dz = d.get("dosage")
        items.append({
            "s": seq, "n": r["name"], "c": r["company"], "o": 1, "a": r["atc"],
            "e": r["ingredients_en"], "f": form_of(r["name"]),
            "i": [[x["code"], x["name"], x["mg"], x["amount"], x["unit"]] for x in d.get("ingredients", [])],
            "b": d.get("basis", ""),
            "d": [dz["per_dose"], dz["times_max"], dz["text"]] if dz else None,
        })
    for seq, r in rx.items():
        if seq in otc:
            continue
        items.append({"s": seq, "n": r["name"], "c": r["company"], "o": 0, "a": r["atc"],
                      "e": r["ingredients_en"], "f": form_of(r["name"])})
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"built": time.strftime("%Y-%m-%d"), "items": items}, f,
                  ensure_ascii=False, separators=(",", ":"))
    print(f"packed {len(items)} items ({len(otc)} OTC, {len(det)} details) -> {OUT} "
          f"{os.path.getsize(OUT) / 1e6:.1f}MB")


if __name__ == "__main__":
    if "--pack" not in sys.argv:
        print("[1/3] OTC list", flush=True)
        collect_list("01", "otc")
        print("[2/3] OTC details", flush=True)
        collect_details()
        print("[3/3] Rx list", flush=True)
        collect_list("02", "rx")
    pack()
