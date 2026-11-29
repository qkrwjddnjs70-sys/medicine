"""동일성분 묶음 + 성분 중복 경고 엔진 (프로토타입).

표현 원칙(약사법): 개인 판정·추천 금지. '정보 제공 + 약사 상담 권고'로만 출력한다.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import nedrug
import pairing
import supp

# 1일 상한 — 출처: 일반의약품 표준 첨부문서(아세트아미노펜 4,000mg), 한국인 영양소 섭취기준 2020 상한섭취량(성인)
DRUG_DAILY_MAX_MG = {
    "아세트아미노펜": 4000,
}
# 같은 효능군(ATC 앞 5자리) — 성분이 달라도 겹치면 경고
CLASS_NAMES = {
    "M01AE": "프로피온산계 소염진통제(이부프로펜·덱시부프로펜·나프록센 등)",
    "M01AB": "아세트산계 소염진통제",
    "N02BA": "살리실산계(아스피린 등)",
    "R06AB": "항히스타민제(클로르페니라민 등)",
    "R06AA": "항히스타민제(디펜히드라민 등)",
}
SUPPLEMENT_UL = {  # 성인 상한섭취량
    "비타민D": (100, "μg"),        # = 4,000 IU
    "비타민A": (3000, "μg RAE"),
    "비타민C": (2000, "mg"),
    "비타민E": (540, "mg α-TE"),
    "비타민B6": (100, "mg"),
    "엽산": (1000, "μg DFE"),
    "나이아신": (35, "mg NE"),
    "아연": (35, "mg"),
    "철": (45, "mg"),
    "칼슘": (2500, "mg"),
    "마그네슘": (350, "mg (보충제 기준)"),
    "셀레늄": (400, "μg"),
}
# 감기약·진통제 안의 같은 계열 성분 → 통일 이름 (성분코드가 염 형태별로 달라도 묶기)
INGR_ALIAS = {
    "덱시부프로펜": "이부프로펜류",
    "이부프로펜": "이부프로펜류",
    "카페인무수물": "카페인",
    "카페인": "카페인",
}


def lookup(q):
    rows = nedrug.search(item_name=q)
    rows = [r for r in rows if r["status"] in ("정상", "")]
    rows.sort(key=lambda r: (not r["name"].startswith(q), r["otc"] != "일반의약품", r["name"]))
    return rows[:20]


def _base_ingr(name):
    return INGR_ALIAS.get(name, name)


TOPICAL = [  # 먹지 않는 약: 이름에 든 말로 제형을 정한다(안 그러면 연고·파스가 '정'으로 나옴)
    ("점안|안연고|세안액", "안약"), ("좌제|좌약", "좌제"), ("네일라카", "네일라카"), ("가글|구강용스프레이|네뷸라이저", "가글·구강용"),
    ("연고|크림|겔|젤|로션|로오숀|오숀|에멀|페이스트|파스타", "연고·크림·겔"),
    ("플라스타|카타플라스마|파프|패취|패치|첩부|파스", "파스(붙이는)"),
    ("외용액|스프레이|에어로솔|에어졸|분무|물파스|외용", "바르는 액·스프레이"), ("껌|트로키|로젠즈", "껌·트로키"),
]


def form_of(name):
    base = name.split("(")[0] if not name.startswith("(") else name
    if re.search(r"구강부착|부착정|아프타치", base):  # 입안 점막에 붙이는 정(삼키지 않음)
        return "입안 부착정(붙이는)"
    if re.search(r"주사|수액|프리필드|바이알|카트리지|펜주|주$|주\d|주키트", base):  # 처방약 주사제(이름이 '…주'로 끝남)
        return "주사제"
    if re.search(r"흡입|인헤일러|에어로솔흡입|디스커스|엘립타|터부헬러", base):
        return "흡입제"
    oral = re.search(r"(연질캡슐|캡슐|캅셀|서방정|장용정|정|시럽|내복액|현탁액)(\d|$|[^가-힣])", base)
    for rx, f in ([] if oral else TOPICAL):
        if re.search(rx, base):
            return f
    if any(k in name for k in ("서방", "이알")):
        return "서방정"
    if "연질캡슐" in name:
        return "연질캡슐"
    if "캡슐" in name:
        return "캡슐"
    if any(k in name for k in ("시럽", "현탁", "내복액", "액")):
        return "시럽·액"
    if re.search(r"산(\d|\(|$)", name.split("(")[0] if not name.startswith("(") else name):
        return "가루(산)"
    if "츄어블" in name or "씹어" in name:
        return "씹는정"
    return "정"


def all_pages(ingr, cap=90):
    out, p = [], 1
    with ThreadPoolExecutor(6) as ex:
        while p <= cap:
            batch = list(ex.map(lambda q: _page(ingr, q), range(p, min(p + 12, cap + 1))))
            for b in batch:
                out.extend(b)
            if any(not b for b in batch):
                break
            p += 12
    return out


def same_composition(seq, name=None):
    """같은 성분·같은 함량·같은 제형 일반의약품 + 같은 성분 다른 제형/함량."""
    target = nedrug.detail(seq)
    if not target["ingredients"]:
        return {"target": target, "same": [], "variants": [], "note": "성분 정보를 찾지 못했습니다."}
    first = target["ingredients"][0]["name"]
    pages = all_pages(first)
    tgt_row = next((r for r in nedrug.search(item_name=name) if r["seq"] == seq), None) if name else None
    tgt_row = tgt_row or next((r for r in pages if r["seq"] == seq), None)
    tgt_en = _en_set(tgt_row["ingredients_en"]) if tgt_row else None
    tgt_mg = target["ingredients"][0]["mg"]
    tgt_form = form_of(tgt_row["name"] if tgt_row else (name or ""))

    cands, seen = [], set()
    for r in pages:
        if r["status"] not in ("정상", "") or r["seq"] in seen or "수출" in r["name"]:
            continue
        seen.add(r["seq"])
        if tgt_en is not None and _en_set(r["ingredients_en"]) != tgt_en:
            continue
        cands.append(dict(r))
    # 제품명에 함량이 없는 후보는 상세페이지로 보충(병렬, 캐시 7일)
    need = [c for c in cands if c["strength_mg"] is None][:80]
    with ThreadPoolExecutor(6) as ex:
        for c, det in zip(need, ex.map(lambda c: nedrug.detail(c["seq"]), need)):
            ing = det["ingredients"]
            c["strength_mg"] = ing[0]["mg"] if ing else None
            c["basis"] = det["basis"]
    same, variants = [], []
    for c in cands:
        c["form"] = form_of(c["name"])
        c["flags"] = _price_flags(c)
        if c["strength_mg"] is not None and tgt_mg is not None and \
                abs(c["strength_mg"] - tgt_mg) < 0.01 and c["form"] == tgt_form:
            same.append(c)
        else:
            variants.append(c)
    same.sort(key=lambda x: x["name"])
    variants.sort(key=lambda x: (x["form"], x["strength_mg"] or 0, x["name"]))
    return {"target": target, "target_row": tgt_row, "form": tgt_form, "same": same,
            "variants": variants[:60], "ingredient": first, "mg": tgt_mg}


def _page(first, p):
    import urllib.parse
    params = {"searchYn": "true", "ingrName1": first, "etcOtcCode": "01", "page": str(p)}
    url = nedrug.BASE + "/searchDrug?" + urllib.parse.urlencode(params)
    return [nedrug._norm(x) for x in nedrug._parse_rows(nedrug._get(url, ttl=7 * 86400))]


def _en_set(s):
    return frozenset(x.strip().lower() for x in (s or "").split("/") if x.strip())


def _price_flags(r):
    f = []
    form = r.get("form") or form_of(r["name"])
    if form == "서방정":
        f.append("서방형: 천천히 녹아 효과가 오래감, 제조 단가↑")
    elif form in ("연질캡슐", "캡슐"):
        f.append("캡슐: 흡수 속도 마케팅, 제조 단가↑")
    elif form in ("시럽·액", "가루(산)"):
        f.append("액상·가루: 삼키기 쉬움, 포장 단가↑")
    return f


def check(cabinet):
    """cabinet: [{type:'drug', seq, name} | {type:'supp', name, nutrients:{비타민D: 25, ...}}]"""
    drugs = [c for c in cabinet if c.get("type") == "drug"]
    supps = [c for c in cabinet if c.get("type") == "supp"]
    details = {}
    with ThreadPoolExecutor(4) as ex:
        for d, det in zip(drugs, ex.map(lambda c: nedrug.detail(c["seq"]), drugs)):
            details[d["seq"]] = det
    rows = {d["seq"]: (nedrug.search(item_name=d["name"]) or [{}]) for d in drugs}
    warnings = []

    # 1) 같은 성분이 2개 이상 제품에
    by_ingr, dup_groups = {}, []
    for d in drugs:
        det = details[d["seq"]]
        for ing in det["ingredients"]:
            by_ingr.setdefault(_base_ingr(ing["name"]), []).append((d, det, ing))
    for ingr, lst in by_ingr.items():
        names = sorted({x[0]["name"] for x in lst})
        if len(names) >= 2:
            dup_groups.append(set(names))
            mixed = len({x[2]["name"] for x in lst}) > 1  # 이부프로펜+덱시부프로펜처럼 다른 염·이성질체
            total = 0.0
            known = True
            for d, det, ing in lst:
                dz = det["dosage"]
                if dz and ing["mg"] is not None:
                    total += ing["mg"] * dz["per_dose"] * dz["times_max"]
                else:
                    known = False
            lim = DRUG_DAILY_MAX_MG.get(ingr)
            level = "주의"
            msg = f"'{ingr}' 성분이 {len(names)}개 제품에 함께 들어 있습니다: " + ", ".join(names)
            if mixed:
                msg += " (성분 형태가 달라 mg 합산 불가 — 같은 계열 진통제를 겹쳐 먹는 셈)"
            elif known and total:
                msg += f". 각 제품을 설명서 최대량대로 먹으면 하루 {total:,.0f}mg"
                if lim:
                    msg += f" (1일 최대 {lim:,}mg)"
                    if total > lim:
                        level = "위험"
            warnings.append({"level": level, "kind": "성분 중복", "msg": msg})

    # 2) 성분은 달라도 같은 효능군(ATC)
    by_cls = {}
    for d in drugs:
        atc = next((r.get("atc", "") for r in rows[d["seq"]] if r.get("seq") == d["seq"]), "")
        for cls in CLASS_NAMES:
            if atc.startswith(cls):
                by_cls.setdefault(cls, set()).add(d["name"])
    for cls, names in by_cls.items():
        if len(names) >= 2 and not any(names <= g for g in dup_groups):
            warnings.append({"level": "주의", "kind": "효능군 중복",
                             "msg": f"{CLASS_NAMES[cls]} 계열이 겹칩니다: " + ", ".join(sorted(names))})

    # 3) 영양제 합산 vs 상한섭취량 (+ 약 성분 중 영양소도 합산)
    sums, src, units = {}, {}, {}
    for s in supps:
        for k, v in (s.get("nutrients") or {}).items():
            amt, unit = (v.get("amount"), v.get("unit")) if isinstance(v, dict) else (v, None)
            try:
                amt = float(amt)
            except (TypeError, ValueError):
                continue
            sums[k] = sums.get(k, 0) + amt
            src.setdefault(k, []).append(s["name"])
            if unit:
                units[k] = unit
    for d in drugs:  # 약에 든 비타민·미네랄(판시딜의 판토텐산칼슘 등)
        det = details[d["seq"]]
        dz = det["dosage"]
        for ing in det["ingredients"]:
            nut = drug_nutrient(ing["name"])
            if not nut or nut not in sums:
                continue
            src[nut].append(d["name"])
            if dz and ing["mg"] is not None and units.get(nut, SUPPLEMENT_UL.get(nut, ("", "mg"))[1]).startswith("mg"):
                sums[nut] += ing["mg"] * dz["per_dose"] * dz["times_max"]
    for k, total in sums.items():
        ul = SUPPLEMENT_UL.get(k)
        unit = ul[1] if ul else units.get(k, "")
        if len(src[k]) >= 2:
            lvl, extra = "참고", ""
            if ul and total > ul[0]:
                lvl, extra = "위험", f" — 성인 상한섭취량 {ul[0]:,}{ul[1]} 초과"
            elif ul and total > ul[0] * 0.8:
                lvl, extra = "주의", f" — 상한섭취량 {ul[0]:,}{ul[1]}의 80% 이상"
            warnings.append({"level": lvl, "kind": "영양소 중복",
                             "msg": f"{k} 합계 {total:,.1f}{unit}: " + ", ".join(src[k]) + extra})
        elif ul and total > ul[0]:
            warnings.append({"level": "위험", "kind": "영양소 과다",
                             "msg": f"{k} {total:,.1f}{ul[1]} — 성인 상한섭취량 {ul[0]:,}{ul[1]} 초과 ({src[k][0]})"})

    # 4) 약 ↔ 영양제 궁합(피해야 할 조합)
    for d in drugs:
        atc = next((r.get("atc", "") for r in rows[d["seq"]] if r.get("seq") == d["seq"]), "")
        names = [i["name"] for i in details[d["seq"]]["ingredients"]]
        for rule in pairing.find(atc, names):
            for av in rule["avoid"]:
                kws = av.get("keywords") or []
                hit = [s["name"] for s in supps
                       if any(k.lower() in (s["name"] + " " + " ".join(s.get("nutrients") or {})).lower() for k in kws)]
                if hit:
                    warnings.append({"level": av["level"], "kind": "약·영양제 궁합",
                                     "msg": f"{d['name']} + {', '.join(hit)}: {av['why']}"})

    order = {"위험": 0, "주의": 1, "참고": 2}
    warnings.sort(key=lambda w: order[w["level"]])
    return {"warnings": warnings,
            "details": {k: v for k, v in details.items()},
            "disclaimer": "이 결과는 식약처 허가정보 기반 참고자료이며 진단·처방이 아닙니다. 복용 전 약사와 상담하세요."}


# 같은 증상에 쓰는 '다른 계열' 일반 정보 (판정 아님 — 일반적 차이만)
ALTERNATIVES = {
    "N02BE": {
        "title": "아세트아미노펜 계열",
        "about": "열·통증을 내리지만 염증을 줄이는 작용은 약함. 위장 부담이 적은 편.",
        "caution": "간 — 음주 중이거나 간질환이 있으면 약사와 상의. 감기약에 자주 섞여 있어 중복 주의.",
        "others": ["M01AE"],
    },
    "M01AE": {
        "title": "이부프로펜·덱시부프로펜·나프록센 계열(소염진통제)",
        "about": "열·통증과 함께 염증(붓기)도 줄임. 생리통·근육통·치통에 자주 쓰임.",
        "caution": "위장 — 공복 복용 주의, 위궤양 병력·신장질환·임신 후기에는 약사와 상의.",
        "others": ["N02BE"],
    },
}


def alternatives(atc):
    for k, v in ALTERNATIVES.items():
        if atc.startswith(k):
            return {"self": v, "others": [dict(ALTERNATIVES[o], atc=o) for o in v["others"]]}
    return None


# 약 성분명(염 형태) → 영양소 이름
DRUG_NUTRIENT = [
    ("판토텐산", "판토텐산"), ("비오틴", "비오틴"), ("피리독신", "비타민B6"), ("티아민", "비타민B1"),
    ("푸르설티아민", "비타민B1"), ("벤포티아민", "비타민B1"), ("리보플라빈", "비타민B2"),
    ("시아노코발라민", "비타민B12"), ("메코발라민", "비타민B12"), ("콜레칼시페롤", "비타민D"),
    ("아스코르브산", "비타민C"), ("니코틴산아미드", "나이아신"), ("토코페롤", "비타민E"),
    ("레티놀", "비타민A"), ("엽산", "엽산"), ("아연", "아연"), ("마그네슘", "마그네슘"),
    ("제일철", "철"), ("철", "철"), ("탄산칼슘", "칼슘"), ("인산수소칼슘", "칼슘"),
]


def drug_nutrient(ingr):
    for key, nut in DRUG_NUTRIENT:
        if ingr.startswith(key) or (key in ("아연", "마그네슘") and key in ingr):
            return nut
    return None


SEARCH_ALIAS = {"철": "철분", "코엔자임Q10": "코엔자임"}


def pairing_for(seq, name=None):
    """약 하나에 대한 '부족해지기 쉬운 영양소 / 피할 조합' + 관련 영양제 예시."""
    det = nedrug.detail(seq)
    row = next((r for r in nedrug.search(item_name=name) if r["seq"] == seq), {}) if name else {}
    names = [i["name"] for i in det["ingredients"]]
    rules = pairing.find(row.get("atc", ""), names)
    nutrients = []
    for r in rules:
        for item in r.get("deplete", []) + r.get("info", []):
            nutrients.append(dict(item, rule=r["title"], kind="deplete" if item in r.get("deplete", []) else "info"))
    with ThreadPoolExecutor(4) as ex:
        prods = list(ex.map(lambda n: supp.search(SEARCH_ALIAS.get(n["nutrient"], n["nutrient"])), nutrients))
    for n, p in zip(nutrients, prods):
        n["products"] = p["items"][:4]
    return {"rules": [{k: r[k] for k in ("title", "avoid", "note")} for r in rules],
            "nutrients": nutrients, "atc": row.get("atc", ""), "limited": supp.KEY == "sample"}
