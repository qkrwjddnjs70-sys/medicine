"""건강기능식품 DB — 식품안전나라 OpenAPI I0030(품목제조신고). 라벨 '표시량'을 1일 섭취량 기준 성분으로 파싱.

인증키: 환경변수 FOODSAFETY_API_KEY (식품안전나라 회원가입 후 무료 발급).
없으면 'sample' 키로 동작하지만 검색 결과가 5건으로 제한된다.
"""
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request

def _load_key():
    k = os.environ.get("FOODSAFETY_API_KEY")
    if not k and os.name == "nt":  # setx 직후엔 실행 중 프로세스에 반영 안 됨 → 레지스트리 직접 조회
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
                k = winreg.QueryValueEx(h, "FOODSAFETY_API_KEY")[0]
        except OSError:
            k = None
    return k or "sample"


KEY = _load_key()
BASE = "http://openapi.foodsafetykorea.go.kr/api"
CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# 이름 정규화 → engine.SUPPLEMENT_UL 키와 맞춘다
NAME_ALIAS = {"셀렌": "셀레늄", "비타민D3": "비타민D", "나이아신아마이드": "나이아신", "철분": "철"}
SKIP = re.compile(r"성상|대장균|붕해|납|카드뮴|수은|비소|세균|수분|산가|과산화물가")
STD_UNIT = {"비타민D": "μg", "비타민A": "μg", "엽산": "μg", "셀레늄": "μg",
            "비타민C": "mg", "비타민E": "mg", "비타민B6": "mg", "나이아신": "mg",
            "아연": "mg", "철": "mg", "칼슘": "mg", "마그네슘": "mg"}


def _get(url, ttl=7 * 86400):
    path = os.path.join(CACHE_DIR, "fs_" + hashlib.md5(url.encode()).hexdigest() + ".json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data


def _norm_name(n):
    n = re.sub(r"\s+", "", n)
    n = re.sub(r"^(\(\d+\)|[\d.)\-·•①-⑳])+", "", n)
    n = re.sub(r"\(.*?\)$", "", n)
    return NAME_ALIAS.get(n, n)


def _norm_amount(name, amt, unit):
    """→ (값, 단위). UL이 있는 영양소는 STD_UNIT으로 환산."""
    u = unit.lower().replace(" ", "")
    if u.startswith(("ug", "μg", "㎍", "mcg")):
        v, su = amt, "μg"
    elif u.startswith(("mg", "㎎")):
        v, su = amt, "mg"
    elif u.startswith("g"):
        v, su = amt * 1000, "mg"
    elif u.startswith("iu"):
        conv = {"비타민D": (1 / 40, "μg"), "비타민A": (0.3, "μg"), "비타민E": (0.67, "mg")}.get(name)
        if not conv:
            return None
        v, su = amt * conv[0], conv[1]
    else:
        return None
    std = STD_UNIT.get(name)
    if std == "μg" and su == "mg":
        v, su = v * 1000, "μg"
    elif std == "mg" and su == "μg":
        v, su = v / 1000, "mg"
    return round(v, 4), su


LINE = re.compile(
    r"^(?P<name>[^:：]+?)\s*[:：]\s*(?:표시량\s*\(?)?\s*(?P<amt>[\d,]+(?:\.\d+)?)\s*"
    r"(?P<unit>[a-zA-Zμ㎍㎎][a-zA-Z\-α ]{0,8}?)\s*/")


def parse_label(stdr):
    out = {}
    for line in re.split(r"[\r\n]+", stdr or ""):
        line = line.strip()
        if not line or "이하" in line or "/kg" in line or SKIP.search(line.split(":")[0]):
            continue
        m = LINE.search(line)
        if not m:
            continue
        name = _norm_name(m.group("name"))
        if not name or len(name) > 20:
            continue
        r = _norm_amount(name, float(m.group("amt").replace(",", "")), m.group("unit"))
        if r:
            out[name] = {"amount": r[0], "unit": r[1]}
    return out


def search(q, limit=100):
    q = q.strip()
    if len(q) < 2:
        return {"items": [], "limited": KEY == "sample"}
    end = 5 if KEY == "sample" else limit
    url = f"{BASE}/{KEY}/I0030/json/1/{end}/PRDLST_NM={urllib.parse.quote(q)}"
    rows = _get(url).get("I0030", {}).get("row") or []
    out = []
    for r in rows:
        out.append({
            "report_no": r.get("PRDLST_REPORT_NO"),
            "name": r.get("PRDLST_NM", ""),
            "company": r.get("BSSH_NM", ""),
            "intake": r.get("NTK_MTHD", ""),
            "function": (r.get("PRIMARY_FNCLTY") or "")[:120],
            "nutrients": parse_label(r.get("STDR_STND", "")),
        })
    # 관련도: 검색어로 시작 > 이름이 짧을수록 > 성분 표시 있음
    out.sort(key=lambda x: (not x["name"].replace(" ", "").startswith(q.replace(" ", "")),
                            not x["nutrients"], len(x["name"])))
    return {"items": out[:30], "limited": KEY == "sample"}


if __name__ == "__main__":
    import sys
    res = search(sys.argv[1] if len(sys.argv) > 1 else "종합비타민")
    for x in res["items"]:
        print(x["name"], "|", x["intake"])
        print("   ", {k: f'{v["amount"]}{v["unit"]}' for k, v in x["nutrients"].items()})
