// 성분노트 판정 엔진 (브라우저용). engine.py의 JS 이식 — 규칙은 data/rules.json(export_rules.py)에서 읽는다.
// 표현 원칙: 개인 판정·추천 금지, 정보 제공 + 약사 상담 권고.
const Engine = (() => {
  let DB = null, RULES = null, BYSEQ = null, loading = null, CATS = null, IMGS = new Set(), POP = {};

  async function load() {
    if (DB) return;
    loading = loading || Promise.all([
      fetch("data/drugs.json").then(r => r.json()),
      fetch("data/rules.json").then(r => r.json()),
      fetch("data/categories.json").then(r => r.json()),
      fetch("data/images.json").then(r => r.ok ? r.json() : []).catch(() => []),
      fetch("data/popularity.json").then(r => r.ok ? r.json() : {}).catch(() => ({})),
    ]).then(([d, r, c, im, pop]) => {
      DB = d.items; RULES = r; CATS = c; IMGS = new Set(im); POP = pop || {}; BYSEQ = new Map(DB.map(x => [x.s, x]));
      for (const x of DB) x._k = norm(x.n);
    });
    return loading;
  }
  const norm = s => (s || "").replace(/\s+/g, "").toLowerCase();
  const enSet = e => (e || "").split("/").map(s => s.trim().toLowerCase()).filter(Boolean).sort().join("/");
  const otcLabel = x => x.o ? "일반의약품" : "전문의약품";

  function row(x) {
    return { seq: x.s, name: x.n, company: x.c, otc: otcLabel(x), ingredients_en: x.e, atc: x.a, form: x.f,
             img: IMGS.has(x.s) ? `img/${x.s}.webp` : null };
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
    hits.sort((a, b) => (!a._k.startsWith(nq)) - (!b._k.startsWith(nq)) || b.o - a.o || a.n.length - b.n.length || a.n.localeCompare(b.n, "ko"));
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
    if (!t.i || !t.i.length) { out.note = "성분 상세 정보가 없습니다."; return out; }
    // 처방약은 처방약·일반약 통틀어, 일반약은 일반약끼리만 비교(처방약으로 바꿔 사는 건 불가능하니)
    const rx = !t.o, key = enSet(t.e), mg = t.i[0][2];
    out.rx = rx;
    for (const x of DB) {
      if ((!rx && !x.o) || enSet(x.e) !== key || !x.i || !x.i.length || /수출용/.test(x.n)) continue;
      const r = { ...row(x), strength_mg: x.i[0][2], flags: rx ? [] : priceFlags(x.f) };
      if (mg != null && x.i[0][2] != null && Math.abs(x.i[0][2] - mg) < 0.01 && x.f === t.f) out.same.push(r);
      else out.variants.push(r);
    }
    out.same.sort((a, b) => a.name.localeCompare(b.name, "ko"));
    out.variants.sort((a, b) => a.form.localeCompare(b.form, "ko") || (a.strength_mg || 0) - (b.strength_mg || 0));
    out.variants = out.variants.slice(0, 60);
    out.sameTotal = out.same.length; out.same = out.same.slice(0, 80);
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


  // ── 증상·분류 키워드 검색 (예: '수면유도제', '종합감기약') ──
  const JAMO = /[ㄱ-ㆎ]/g;  // 오타로 붙은 낱자(ㅐ, ㄱ 등)
  const SUFFIX = /(추천|종류|비교|순위|브랜드|제품|뭐가좋아|뭐있어|좋은거|알려줘)+$/;
  function findCategory(q) {
    const nq = norm(q).replace(JAMO, "").replace(SUFFIX, "");
    if (nq.length < 2) return null;
    for (const c of CATS.categories) if (c.aliases.some(a => a === nq)) return c;
    for (const c of CATS.categories)
      if (c.aliases.some(a => (a.length >= 3 && a.startsWith(nq) && nq.length >= 3) || (nq.startsWith(a) && nq.length - a.length <= 1)))
        return c;
    return null;
  }
  let CAT_ROLES = null;  // 분류 화면을 만드는 동안만: 그 분류에서 맞는 성분 역할(categories.json c.roles)을 먼저 본다
  function roleOf(name) {
    if (CAT_ROLES) for (const [k, label, flag] of CAT_ROLES) if (name.includes(k)) return { label, flag };
    for (const [k, label, flag] of CATS.roles) if (name.includes(k)) return { label, flag };
    return null;
  }
  const SALT = /(브롬화수소산염수화물|염산염수화물|염산염|말레산염|숙신산염|석시네이트|나트륨|무수물|수화물|\s*\(.*\)|\s*건조엑스.*|\s*연조엑스.*|\s*유동엑스.*|엑스산|가루|파우더)$/;
  const shortName = n0 => { let n = n0, p; do { p = n; n = n.replace(SALT, "").trim(); } while (n !== p); return n === "염화" ? n0 : (n || p); };  // 염화나트륨이 "염화"로 잘리지 않게
  function rolesOf(x) {
    const out = [], flags = new Set();
    for (const i of ingredients(x)) {
      const r = roleOf(i.name);
      out.push({ name: i.name, short: shortName(i.name), amount: i.amount, unit: i.unit, role: r ? r.label : "" });
      if (r && r.flag) flags.add(r.flag);
    }
    return { ingr: out, flags: [...flags] };
  }
  const UNIT = { "밀리그램": "mg", "그램": "g", "마이크로그램": "μg", "밀리리터": "mL", "단위": "단위", "국제단위": "IU" };
  function card(x) {
    const r = rolesOf(x);
    return { ...row(x), ingr: r.ingr.map(i => ({ ...i, unit: UNIT[i.unit] || i.unit })), flags: r.flags,
             basis: x.b || "", dosage: x.d ? x.d[2] : "" };
  }
  // 같은 분류(같은 묶음) 브랜드끼리 비교한 '특징' 뱃지. 사실 비교만 — 효능 우열·추천 표현 금지.
  const FORMS = [
    [/서방|8시간|이알/, "서방형(천천히 녹음)"], [/츄어블/, "씹어 먹는 제형"], [/패취|패치/, "붙이는 제형"],
    [/스프레이|분무/, "뿌리는 제형"], [/폼/, "폼 제형"], [/연질캡슐|리퀴겔|리퀴캡/, "연질캡슐"],
    [/내복액|시럽|현탁액|드링크|액(?!\d)/, "액상형"], [/산$|과립/, "가루형"],
  ];
  const formOf = b => { const n = b.name.replace(/\(.*?\)/g, ""); const f = FORMS.find(([re]) => re.test(n)); return f ? f[1] : null; };
  const hasFlag = (b, re) => b.flags.some(f => re.test(f));
  function addBadges(bs) {
    bs.forEach(b => b.badges = []);
    if (bs.length < 2) { bs.forEach(b => { const k = new Set(b.ingr.map(i => i.short)).size; b.badges.push({ t: k === 1 ? "단일 성분" : `성분 ${k}가지`, k: "info", h: "이 제품에 든 주요 성분 수" }); }); return; }
    const top = bs.filter(b => b.reviews != null).sort((p, q) => q.reviews - p.reviews);
    if (top.length >= 2 && top[0].reviews > top[1].reviews * 1.2) top[0].badges.push({ t: "후기 최다", k: "pop", h: "이 분류 대표 브랜드 중 네이버 후기 글이 가장 많음" });
    const nIng = b => new Set(b.ingr.map(i => i.short)).size;
    const counts = bs.map(nIng), lo = Math.min(...counts), hi = Math.max(...counts);
    const minority = k => k > 0 && k <= bs.length / 2;  // 절반 이하만 가진 특징이어야 '특장점'
    const singles = counts.filter(x => x === 1).length;
    if (hi > lo) bs.forEach(b => {
      const n = nIng(b);
      if (n === 1 && minority(singles)) b.badges.push({ t: "단일 성분", k: "info", h: "다른 브랜드는 여러 성분을 섞었지만 이 제품은 한 가지 성분" });
      else if (n === lo && n > 1 && counts.filter(x => x === lo).length === 1) b.badges.push({ t: `성분 ${n}가지로 가장 단순`, k: "info", h: "이 분류 대표 브랜드 중 성분 수가 가장 적음" });
      if (n === hi && hi >= 4 && counts.filter(x => x === hi).length === 1) b.badges.push({ t: `성분 ${n}가지로 가장 많음`, k: "info", h: "여러 증상 성분을 한 번에 담은 복합제" });
    });
    for (const [re, label, why] of [[/카페인/, "카페인 없음", "다른 브랜드 일부에는 카페인이 들어 있음"],
                                     [/졸림/, "졸림 성분 없음", "다른 브랜드 일부에는 졸릴 수 있는 성분이 들어 있음"],
                                     [/혈압/, "혈압 주의 성분 없음", "다른 브랜드 일부에는 혈압을 올릴 수 있는 성분이 들어 있음"]]) {
      const withF = bs.filter(b => hasFlag(b, re));
      if (withF.length && minority(bs.length - withF.length)) bs.filter(b => !hasFlag(b, re)).forEach(b => b.badges.push({ t: label, k: "free", h: why }));
    }
    const forms = bs.map(formOf);
    bs.forEach((b, i) => { const f = forms[i]; if (f && forms.filter(x => x === f).length <= Math.max(1, Math.floor(bs.length / 3))) b.badges.push({ t: f, k: "form", h: "이 분류에서 흔하지 않은 제형" }); });
    bs.forEach(b => {
      const n = same(b.seq).same.length - 1;
      if (n >= 5) b.badges.push({ t: `같은 성분 제품 ${n}개`, k: "info", h: "성분·함량·제형이 똑같은 다른 회사 제품 수" });
      // 위 특징에 하나도 안 걸린 카드도 비지 않게 기본 사실(성분 수·같은 성분 수)을 붙인다
      if (!b.badges.length) {
        const k = nIng(b);
        b.badges.push({ t: k === 1 ? "단일 성분" : `성분 ${k}가지`, k: "info", h: "이 제품에 든 주요 성분 수" });
        if (n >= 1) b.badges.push({ t: `같은 성분 제품 ${n}개`, k: "info", h: "성분·함량·제형이 똑같은 다른 회사 제품 수" });
      }
    });
  }

  function inCategory(x, m) {
    if (!x.o || !x.i || !x.i.length) return false;
    if (!(m.atc || []).some(a => (x.a || "").startsWith(a))) return false;
    if (m.nameRx && !new RegExp(m.nameRx).test(x.n)) return false;
    const names = x.i.map(i => i[1]);
    if ((m.excludeIngr || []).some(k => names.some(n => n.includes(k)))) return false;
    const roles = names.map(n => (roleOf(n) || {}).label);
    if (m.requireRole && !m.requireRole.some(r => roles.includes(r))) return false;
    if (m.excludeRole && m.excludeRole.some(r => roles.includes(r))) return false;
    return true;
  }
  function category(c) {
    CAT_ROLES = c.roles || null;
    try { return categoryInner(c); } finally { CAT_ROLES = null; }
  }
  function categoryInner(c) {
    const items = DB.filter(x => inCategory(x, c.match));
    const brands = [], seen = new Set(), counts = (POP.counts || {});
    // 분류 안 나누기(split): 성분 키워드로 '바르는/먹는'처럼 묶음. 어디에도 안 걸리면 마지막 묶음.
    // nameRx가 있는 묶음(예: 붙이는 부착정)은 성분이 같아도 제품 이름으로 먼저 가른다
    const partOf = (names, pname) => {
      if (!c.split) return 0;
      const j = c.split.findIndex(sp => sp.nameRx && new RegExp(sp.nameRx).test(pname || ""));
      if (j >= 0) return j;
      const i = c.split.findIndex(sp => !sp.nameRx && (sp.ingr || []).some(k => names.some(n => n.includes(k))));
      return i < 0 ? c.split.length - 1 : i;
    };
    for (const b of c.brands) {
      const nb = norm(b);
      const hit = DB.filter(x => x.o && x.i && x.i.length && x._k.startsWith(nb) && !/수출용/.test(x.n))
        .sort((p, q) => (IMGS.has(q.s) - IMGS.has(p.s)) || p.n.length - q.n.length)[0];
      if (hit && !seen.has(hit.s)) {
        seen.add(hit.s);
        brands.push({ ...card(hit), reviews: counts[b] ?? null, part: partOf(hit.i.map(i => i[1]), hit.n) });
      }
    }
    brands.sort((p, q) => (q.reviews ?? -1) - (p.reviews ?? -1));  // 인기순(후기 글 수) 내림차순
    const parts = c.split ? c.split.length : 1;
    for (let pi = 0; pi < parts; pi++) addBadges(brands.filter(b => !c.split || b.part === pi));
    const groups = new Map();
    for (const x of items) {
      if (/수출용/.test(x.n)) continue;
      const r = rolesOf(x);
      const key = [...new Set(r.ingr.map(i => i.short))].sort().join(" + "), part = partOf(x.i.map(i => i[1]), x.n), gk = key + "#" + part;
      if (!groups.has(gk)) groups.set(gk, { key, roles: [...new Set(r.ingr.map(i => i.role).filter(Boolean))], flags: r.flags, items: [], part });
      groups.get(gk).items.push(row(x));
    }
    const gl = [...groups.values()].sort((a, b) => b.items.length - a.items.length);
    gl.forEach(g => g.items.sort((a, b) => (!!b.img - !!a.img) || a.name.localeCompare(b.name, "ko")));
    return { id: c.id, title: c.title, summary: c.summary, points: c.points || [], cautions: c.cautions,
             total: items.filter(x => !/수출용/.test(x.n)).length, brands, groupCount: gl.length,
             groups: c.split ? c.split.flatMap((_, i) => gl.filter(g => g.part === i).slice(0, 8)) : gl.slice(0, 12),
             parts: c.split ? c.split.map(sp => sp.title) : null, howto: c.split ? c.split.map(sp => sp.howto || null) : null, popUpdated: POP.updated || null };
  }
  const categoryList = () => CATS.categories.map(c => ({ id: c.id, title: c.title }));
  const categoryById = id => { const c = CATS.categories.find(c => c.id === id); return c ? category(c) : null; };

  // ── 내 약통: 서로 흡수를 방해하는 것끼리 떨어뜨린 '참고' 시간표 (처방·라벨 지시가 우선)
  function schedule(cabinet) {
    const SLOTS = [
      { id: "empty_am", label: "아침 공복", hint: "기상 직후 · 식사 30~60분 전", items: [] },
      { id: "after_am", label: "아침 식후", hint: "식사 직후", items: [] },
      { id: "after_lunch", label: "점심 식후", hint: "아침 약과 2~4시간 떨어뜨리기", items: [] },
      { id: "after_dinner", label: "저녁 식후", hint: "식사 직후", items: [] },
      { id: "bedtime", label: "자기 전", hint: "졸릴 수 있는 것", items: [] },
    ];
    const byId = Object.fromEntries(SLOTS.map(s => [s.id, s]));
    const notes = [];
    const IRON = /철분|(?:^|\s)철(?:\s|$)|훼럼|페럼|헤모/, MIN = /칼슘|마그네슘|아연/;
    const items = (cabinet || []).map(c => {
      if (c.type === "drug") {
        const x = BYSEQ.get(c.seq);
        if (!x) return null;
        return { kind: "drug", name: x.n, atc: x.a || "", flags: rolesOf(x).flags, text: `${x.n} ${ingredients(x).map(i => i.name).join(" ")}` };
      }
      return { kind: "supp", name: c.name || "영양제", atc: "", flags: [], text: `${c.name || ""} ${Object.keys(c.nutrients || {}).join(" ")}` };
    }).filter(Boolean);
    const has = (rx, atc) => items.some(it => rx.test(it.text) || (atc && atc.test(it.atc)));
    // 철·칼슘·마그네슘·아연은 영양제에서만 본다(약 성분명의 염 '…칼슘'·'…마그네슘'은 제외)
    const hasSupp = rx => items.some(it => it.kind === "supp" && rx.test(it.text));
    const thyroid = has(/레보티록신/, /^H03AA/), bisphos = has(/알렌드론|리세드론|이반드론/, /^M05B[AB]/),
          abx = has(/플록사신|사이클린/, /^J01(MA|AA)/), ppi = has(/프라졸/, /^A02BC/);
    const block = thyroid || bisphos || abx, iron = hasSupp(IRON), mineral = hasSupp(MIN);

    for (const it of items) {
      const t = it.text, a = it.atc;
      let slot = "after_am", reason = "식후";
      if (/알렌드론|리세드론|이반드론/.test(t) || /^M05B[AB]/.test(a)) { slot = "empty_am"; reason = "일어나자마자 맹물과 함께, 30분 눕지 않기"; }
      else if (/레보티록신/.test(t) || /^H03AA/.test(a)) { slot = "empty_am"; reason = "아침 식사 30~60분 전 공복"; }
      else if (/프라졸/.test(t) || /^A02BC/.test(a)) { slot = "empty_am"; reason = "보통 아침 식사 전"; }
      else if (/디펜히드라민|독시라민/.test(t) || it.flags.some(f => /졸/.test(f))) { slot = "bedtime"; reason = "졸릴 수 있음"; }
      else if (/스타틴/.test(t) || /^C10(AA|BA)/.test(a)) { slot = "after_dinner"; reason = "일부 스타틴은 저녁 복용 안내(제품마다 다름)"; }
      else if (it.kind === "supp" && IRON.test(t)) {
        if (block) { slot = "after_lunch"; reason = "아침 공복 약과 시간 떼기"; }
        else { slot = "after_am"; reason = "철분은 칼슘 등과 시간 떼기"; }
      }
      else if (it.kind === "supp" && /칼슘|마그네슘/.test(t)) { slot = "after_dinner"; reason = iron || block ? "철분·공복 약과 시간 떼기" : "식후"; }
      else if (it.kind === "supp" && /아연/.test(t)) { slot = block || iron ? "after_lunch" : "after_am"; reason = block || iron ? "공복 약·철분과 시간 떼기" : "빈속에 먹으면 속이 불편할 수 있음"; }
      else if (/이부프로펜|덱시부프로펜|나프록센|아스피린/.test(t) || /^M01A/.test(a)) { slot = "after_am"; reason = "위 부담을 줄이려고 식후"; }
      else if (/히드로클로로티아지드|인다파미드|푸로세미드|토르세미드/.test(t) || /^C03/.test(a)) { slot = "after_am"; reason = "밤에 화장실 가지 않도록 오전"; }
      else if (/오메가|EPA|DHA|루테인|비타민D|비타민E|비타민A|코엔자임/.test(t)) { slot = "after_am"; reason = "기름에 녹는 성분이라 식사와 함께"; }
      byId[slot].items.push({ name: it.name, kind: it.kind, reason });
    }
    if (thyroid && (iron || mineral)) notes.push("갑상선호르몬제(레보티록신)와 칼슘·철·마그네슘은 4시간 이상 떨어뜨리세요.");
    if (thyroid && ppi) notes.push("위산 억제제(…프라졸)는 레보티록신 흡수를 줄일 수 있어요. 같은 아침 공복에 두었으니 복용 순서와 간격은 의사·약사에게 확인하세요.");
    if (bisphos && (iron || mineral)) notes.push("골다공증약을 먼저 먹고, 칼슘·철·마그네슘은 최소 30분(이반드로네이트는 60분) 지난 뒤에 드세요.");
    if (abx && (iron || mineral)) notes.push("퀴놀론·테트라사이클린계 항생제와 칼슘·철·마그네슘·아연은 2~4시간 떨어뜨리세요.");
    if (iron && items.some(i => i.kind === "supp" && !IRON.test(i.text) && /칼슘/.test(i.text))) notes.push("철분과 칼슘은 서로 흡수를 방해해서 다른 시간대에 두었어요.");
    return { slots: SLOTS.filter(s => s.items.length), notes };
  }

  return { load, search, same, check, schedule, pairingFor, get: seq => BYSEQ && BYSEQ.get(seq),
           findCategory: q => { const c = findCategory(q); return c ? category(c) : null; }, categoryList, categoryById,
           row: seq => BYSEQ && BYSEQ.has(seq) ? row(BYSEQ.get(seq)) : null,
           // 정적 페이지 생성기(build_pages.mjs)용
           _x: () => ({ DB, RULES, CATS, rolesOf, shortName, card, inCategory, findPairing, ingredients, enSet }) };
})();
