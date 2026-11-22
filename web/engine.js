// 성분노트 판정 엔진 (브라우저용). engine.py의 JS 이식 — 규칙은 data/rules.json(export_rules.py)에서 읽는다.
// 표현 원칙: 개인 판정·추천 금지, 정보 제공 + 약사 상담 권고.
const Engine = (() => {
  let DB = null, RULES = null, BYSEQ = null, loading = null;

  async function load() {
    if (DB) return;
    loading = loading || Promise.all([
      fetch("data/drugs.json").then(r => r.json()),
      fetch("data/rules.json").then(r => r.json()),
    ]).then(([d, r]) => {
      DB = d.items; RULES = r; BYSEQ = new Map(DB.map(x => [x.s, x]));
      for (const x of DB) x._k = norm(x.n);
    });
    return loading;
  }
  const norm = s => (s || "").replace(/\s+/g, "").toLowerCase();
  const enSet = e => (e || "").split("/").map(s => s.trim().toLowerCase()).filter(Boolean).sort().join("/");
  const otcLabel = x => x.o ? "일반의약품" : "전문의약품";

  function row(x) {
    return { seq: x.s, name: x.n, company: x.c, otc: otcLabel(x), ingredients_en: x.e, atc: x.a, form: x.f };
  }

  function search(q) {
    const nq = norm(q);
    if (nq.length < 2) return [];
    let hits = DB.filter(x => x._k.includes(nq));
    if (hits.length < 5) {  // 성분명으로도 찾기 (예: '아세트아미노펜', 'ibuprofen')
      const more = DB.filter(x => !x._k.includes(nq) &&
        (norm(x.e).includes(nq) || (x.i || []).some(i => norm(i[1]).includes(nq))));
      hits = hits.concat(more);
    }
    hits.sort((a, b) => (!a._k.startsWith(nq)) - (!b._k.startsWith(nq)) || b.o - a.o || a.n.localeCompare(b.n, "ko"));
    return hits.slice(0, 20).map(row);
  }

  function ingredients(x) {
    return (x.i || []).map(i => ({ code: i[0], name: i[1], mg: i[2], amount: i[3] ?? i[2], unit: i[4] ?? "밀리그램" }));
  }

  function priceFlags(form) {
    if (form === "서방정") return ["서방형: 천천히 녹아 효과가 오래감, 제조 단가↑"];
    if (form === "연질캡슐" || form === "캡슐") return ["캡슐: 흡수 속도 마케팅, 제조 단가↑"];
    if (form === "시럽·액" || form === "가루(산)") return ["액상·가루: 삼키기 쉬움, 포장 단가↑"];
    return [];
  }

  function alternatives(atc) {
    for (const [k, v] of Object.entries(RULES.alternatives)) {
      if ((atc || "").startsWith(k))
        return { self: v, others: v.others.map(o => ({ ...RULES.alternatives[o], atc: o })) };
    }
    return null;
  }

  function same(seq) {
    const t = BYSEQ.get(seq);
    const target = { ingredients: ingredients(t), basis: t.b || "", dosage: t.d ? { text: t.d[2] } : null };
    const out = { target, form: t.f, same: [], variants: [], alternatives: alternatives(t.a) };
    if (!t.i || !t.i.length) { out.note = t.o ? "성분 상세 정보가 없습니다." : "전문의약품은 같은 성분 비교를 제공하지 않습니다(일반의약품 전용)."; return out; }
    const key = enSet(t.e), mg = t.i[0][2];
    for (const x of DB) {
      if (!x.o || enSet(x.e) !== key || !x.i || !x.i.length) continue;
      const r = { ...row(x), strength_mg: x.i[0][2], flags: priceFlags(x.f) };
      if (mg != null && x.i[0][2] != null && Math.abs(x.i[0][2] - mg) < 0.01 && x.f === t.f) out.same.push(r);
      else out.variants.push(r);
    }
    out.same.sort((a, b) => a.name.localeCompare(b.name, "ko"));
    out.variants.sort((a, b) => a.form.localeCompare(b.form, "ko") || (a.strength_mg || 0) - (b.strength_mg || 0));
    out.variants = out.variants.slice(0, 60);
    return out;
  }

  const baseIngr = n => RULES.ingrAlias[n] || n;
  function drugNutrient(ingr) {
    for (const [key, nut] of RULES.drugNutrient)
      if (ingr.startsWith(key) || ((key === "아연" || key === "마그네슘") && ingr.includes(key))) return nut;
    return null;
  }
  function findPairing(atc, names) {
    atc = atc || "";
    return RULES.pairing.filter(r => (r.match.atc || []).some(a => atc && atc.startsWith(a)) ||
      (r.match.ingr || []).some(k => names.some(n => n.includes(k))));
  }

  function check(cabinet) {
    const drugs = cabinet.filter(c => c.type === "drug" && BYSEQ.has(c.seq));
    const supps = cabinet.filter(c => c.type === "supp");
    const W = [];
    const UL = RULES.supplementUL;

    // 1) 같은 성분이 2개 이상 제품에
    const byIngr = {}, dupGroups = [];
    for (const d of drugs) {
      const x = BYSEQ.get(d.seq);
      for (const ing of ingredients(x)) (byIngr[baseIngr(ing.name)] ||= []).push([x, ing]);
    }
    for (const [ingr, lst] of Object.entries(byIngr)) {
      const names = [...new Set(lst.map(([x]) => x.n))].sort();
      if (names.length < 2) continue;
      dupGroups.push(new Set(names));
      const mixed = new Set(lst.map(([, i]) => i.name)).size > 1;
      let total = 0, known = true;
      for (const [x, ing] of lst) {
        if (x.d && ing.mg != null) total += ing.mg * x.d[0] * x.d[1]; else known = false;
      }
      const lim = RULES.drugDailyMaxMg[ingr];
      let level = "주의", msg = `'${ingr}' 성분이 ${names.length}개 제품에 함께 들어 있습니다: ${names.join(", ")}`;
      if (mixed) msg += " (성분 형태가 달라 mg 합산 불가 — 같은 계열 진통제를 겹쳐 먹는 셈)";
      else if (known && total) {
        msg += `. 각 제품을 설명서 최대량대로 먹으면 하루 ${Math.round(total).toLocaleString()}mg`;
        if (lim) { msg += ` (1일 최대 ${lim.toLocaleString()}mg)`; if (total > lim) level = "위험"; }
      }
      W.push({ level, kind: "성분 중복", msg });
    }

    // 2) 성분은 달라도 같은 효능군(ATC)
    const byCls = {};
    for (const d of drugs) {
      const x = BYSEQ.get(d.seq);
      for (const cls of Object.keys(RULES.classNames)) if ((x.a || "").startsWith(cls)) (byCls[cls] ||= new Set()).add(x.n);
    }
    for (const [cls, names] of Object.entries(byCls)) {
      if (names.size >= 2 && !dupGroups.some(g => [...names].every(n => g.has(n))))
        W.push({ level: "주의", kind: "효능군 중복", msg: `${RULES.classNames[cls]} 계열이 겹칩니다: ${[...names].sort().join(", ")}` });
    }

    // 3) 영양제 합산 vs 상한섭취량 (+ 약 속 비타민·미네랄)
    const sums = {}, src = {}, units = {};
    for (const s of supps) for (const [k, v] of Object.entries(s.nutrients || {})) {
      const amt = parseFloat(typeof v === "object" ? v.amount : v);
      if (!isFinite(amt)) continue;
      sums[k] = (sums[k] || 0) + amt; (src[k] ||= []).push(s.name);
      if (typeof v === "object" && v.unit) units[k] = v.unit;
    }
    for (const d of drugs) {
      const x = BYSEQ.get(d.seq);
      for (const ing of ingredients(x)) {
        const nut = drugNutrient(ing.name);
        if (!nut || !(nut in sums)) continue;
        src[nut].push(x.n);
        const unit = units[nut] || (UL[nut] ? UL[nut][1] : "mg");
        if (x.d && ing.mg != null && unit.startsWith("mg")) sums[nut] += ing.mg * x.d[0] * x.d[1];
      }
    }
    for (const [k, total] of Object.entries(sums)) {
      const ul = UL[k], unit = ul ? ul[1] : (units[k] || "");
      if (src[k].length >= 2) {
        let lvl = "참고", extra = "";
        if (ul && total > ul[0]) { lvl = "위험"; extra = ` — 성인 상한섭취량 ${ul[0].toLocaleString()}${ul[1]} 초과`; }
        else if (ul && total > ul[0] * 0.8) { lvl = "주의"; extra = ` — 상한섭취량 ${ul[0].toLocaleString()}${ul[1]}의 80% 이상`; }
        W.push({ level: lvl, kind: "영양소 중복", msg: `${k} 합계 ${total.toFixed(1)}${unit}: ${src[k].join(", ")}${extra}` });
      } else if (ul && total > ul[0]) {
        W.push({ level: "위험", kind: "영양소 과다", msg: `${k} ${total.toFixed(1)}${ul[1]} — 성인 상한섭취량 ${ul[0].toLocaleString()}${ul[1]} 초과 (${src[k][0]})` });
      }
    }

    // 4) 약 ↔ 영양제 궁합
    for (const d of drugs) {
      const x = BYSEQ.get(d.seq);
      for (const rule of findPairing(x.a, ingredients(x).map(i => i.name))) for (const av of rule.avoid) {
        const kws = av.keywords || [];
        const hit = supps.filter(s => kws.some(k => (s.name + " " + Object.keys(s.nutrients || {}).join(" ")).toLowerCase().includes(k.toLowerCase()))).map(s => s.name);
        if (hit.length) W.push({ level: av.level, kind: "약·영양제 궁합", msg: `${x.n} + ${hit.join(", ")}: ${av.why}` });
      }
    }
    const order = { "위험": 0, "주의": 1, "참고": 2 };
    W.sort((a, b) => order[a.level] - order[b.level]);
    return { warnings: W, disclaimer: "이 결과는 식약처 허가정보 기반 참고자료이며 진단·처방이 아닙니다. 복용 전 약사와 상담하세요." };
  }

  async function pairingFor(seq) {
    const x = BYSEQ.get(seq);
    const rules = findPairing(x.a, ingredients(x).map(i => i.name));
    const nutrients = [];
    for (const r of rules) {
      for (const it of r.deplete || []) nutrients.push({ ...it, rule: r.title, kind: "deplete" });
      for (const it of r.info || []) nutrients.push({ ...it, rule: r.title, kind: "info" });
    }
    const res = await Promise.all(nutrients.map(n =>
      fetch("api/supp?q=" + encodeURIComponent(RULES.searchAlias[n.nutrient] || n.nutrient)).then(r => r.json()).catch(() => ({ items: [] }))));
    nutrients.forEach((n, i) => { n.products = (res[i].items || []).slice(0, 4); });
    return { rules: rules.map(r => ({ title: r.title, avoid: r.avoid, note: r.note })), nutrients, limited: res.some(r => r.limited) };
  }

  return { load, search, same, check, pairingFor, get: seq => BYSEQ && BYSEQ.get(seq) };
})();
