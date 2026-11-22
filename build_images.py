"""일반의약품 제품 이미지 수집 → web/img/{seq}.webp (+ web/data/images.json 목록)

의약품안전나라 상세 페이지에 base64로 박힌 '포장/용기정보' 이미지(없으면 '낱알' 이미지)를 꺼내
240px webp 썸네일로 저장. 재개 가능(이미 있거나 이미지 없음으로 기록된 seq는 건너뜀).
  python build_images.py            # 분류 대표 브랜드 먼저, 이어서 일반약 전체
  python build_images.py --featured # 대표 브랜드만
  python build_images.py --index    # images.json만 다시 생성
"""
import base64, io, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
import nedrug

ROOT = os.path.dirname(os.path.abspath(__file__))
IMG_DIR = os.path.join(ROOT, "web", "img")
NONE_LOG = os.path.join(ROOT, "data", "build", "img_none.txt")
INDEX = os.path.join(ROOT, "web", "data", "images.json")
DETAIL = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={}"
IMG_RE = re.compile(r'<img src="data:image/(\w+);base64,([^"]+)"\s+alt="[^"]*?(포장/용기정보|낱알)"')
WORKERS = 3


def extract(seq):
    html = nedrug._get_ref(DETAIL.format(seq), cache=False)
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    found = {kind: data for _, data, kind in IMG_RE.findall(html)}
    data = found.get("포장/용기정보") or found.get("낱알")
    if not data:
        return None
    im = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
    im.thumbnail((240, 240))
    out = io.BytesIO()
    im.save(out, "WEBP", quality=72, method=6)
    return out.getvalue()


def done_set():
    have = {f[:-5] for f in os.listdir(IMG_DIR) if f.endswith(".webp")}
    none = set(open(NONE_LOG, encoding="utf-8").read().split()) if os.path.exists(NONE_LOG) else set()
    return have, none


def work(seq):
    err = None
    for attempt in range(3):
        try:
            b = extract(seq)
            if b is None:
                with open(NONE_LOG, "a", encoding="utf-8") as f:
                    f.write(seq + "\n")
            else:
                with open(os.path.join(IMG_DIR, seq + ".webp"), "wb") as f:
                    f.write(b)
            return
        except Exception as e:  # 네트워크 일시 오류는 재시도
            err = e
            time.sleep(3 * (attempt + 1))
    print("  fail", seq, err, flush=True)


def write_index():
    have, _ = done_set()
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(sorted(have), f, separators=(",", ":"))
    print(f"images.json: {len(have)}개", flush=True)


def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(NONE_LOG), exist_ok=True)
    if "--index" in sys.argv:
        return write_index()
    items = json.load(open(os.path.join(ROOT, "web", "data", "drugs.json"), encoding="utf-8"))["items"]
    otc = [x for x in items if x["o"]]
    cats = json.load(open(os.path.join(ROOT, "web", "data", "categories.json"), encoding="utf-8"))["categories"]
    brands = [b for c in cats for b in c["brands"]]
    featured = [x["s"] for x in otc if any(x["n"].startswith(b) for b in brands)]
    fset = set(featured)
    order = featured if "--featured" in sys.argv else featured + [x["s"] for x in otc if x["s"] not in fset]
    have, none = done_set()
    todo = [s for s in dict.fromkeys(order) if s not in have and s not in none]
    print(f"todo {len(todo)} (featured {len(featured)})", flush=True)
    with ThreadPoolExecutor(WORKERS) as ex:
        for i, _ in enumerate(ex.map(work, todo), 1):
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
                write_index()
    write_index()


if __name__ == "__main__":
    main()
