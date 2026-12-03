// 검색엔진용 정적 페이지 생성기 — web/engine.js를 그대로 돌려 같은 판정으로 HTML을 찍어낸다.
//   node build_pages.mjs            → web/drug/{seq}.html, web/cat/{id}.html, web/ingr/{n}.html,
//                                      web/pair/{a}-{b}.html, web/list/*.html, web/sitemap.xml, web/robots.txt
// 데이터(drugs.json·categories.json·rules.json·images.json·popularity.json)를 바꾼 뒤 다시 돌리면 된다.
// 얇은 페이지(사진 없고 같은 성분 제품도 없음)는 noindex로 두고 사이트맵에서 뺀다.
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.SITE_BASE || "https://medicine.qkrwjddnjs70.workers.dev";
const WEB = path.resolve("web");
const TODAY = new Date().toISOString().slice(0, 10);

// ── 엔진 로드 (브라우저 fetch를 로컬 파일 읽기로 대체)
globalThis.fetch = async p => ({ ok: true, json: async () => JSON.parse(fs.readFileSync(path.join(WEB, p), "utf8")) });
const Engine = new Function(fs.readFileSync(path.join(WEB, "engine.js"), "utf8") + "\nreturn Engine;")();
await Engine.load();
const { DB, RULES, CATS, rolesOf, card, inCategory, findPairing } = Engine._x();

// ── 공통
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const clean = n => n.replace(/\(.*?\)|\[.*?\]/g, "").trim();           // '아론정(독시라민숙신산염)' → '아론정'
const short = n => clean(n).replace(/\d+(\.\d+)?\s*(밀리그램|밀리그람|mg|ml|밀리리터)$/i, "").trim();
const UNIT = { "밀리그램": "mg", "그램": "g", "마이크로그램": "μg", "밀리리터": "mL", "국제단위": "IU" };
const amt = i => i.amount == null ? "" : `${i.amount}${UNIT[i.unit] || i.unit || ""}`;
const DISC = "식약처 의약품 허가정보(의약품안전나라)를 정리한 참고 정보이며 진단·처방이나 특정 제품 추천이 아닙니다. 복용 전 약사와 상담하세요.";
const sitemap = [];
// 받침에 맞는 조사: josa("아론정","와","과") → "아론정과"
const josa = (w, a, b) => { const c = w.charCodeAt(w.length - 1) - 0xac00; const jong = c >= 0 && c < 11172 ? c % 28 : 0; return w + (jong ? b : a); };
const push = (m, k, v) => (m.get(k) || m.set(k, []).get(k)).push(v);

function page({ url, title, desc, h1, body, crumbs = [], index = true, jsonld = null }) {
  if (index) sitemap.push(url);
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(desc)}">
<link rel="canonical" href="${BASE}${url}">
${index ? "" : '<meta name="robots" content="noindex,follow">'}
<meta property="og:title" content="${esc(title)}"><meta property="og:description" content="${esc(desc)}">
<meta property="og:type" content="article"><meta property="og:url" content="${BASE}${url}"><meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="성분노트"><meta property="og:image" content="${BASE}/og.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">
${jsonld ? `<script type="application/ld+json">${JSON.stringify(jsonld)}</script>` : ""}
<link rel="stylesheet" href="/static.css">
</head><body>
<header><a class="logo" href="/">성분노트</a><span>같은 성분 · 중복 체크</span><a class="hl" href="/list/">전체 목록</a></header>
<main>
<nav class="crumb"><a href="/">홈</a>${crumbs.map(([t, u]) => ` › ${u ? `<a href="${u}">${esc(t)}</a>` : esc(t)}`).join("")}</nav>
<h1>${esc(h1)}</h1>
${body}
<p class="disc">${DISC}</p>
</main>
<footer>식약처 허가정보 기반 · 정보 기준일 ${TODAY} · <a href="/">성분노트 앱에서 약통 중복 체크하기</a></footer>
</body></html>`;
}
const write = (rel, html) => { const f = path.join(WEB, rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, html); };
const link = x => `<a href="/drug/${x.s ?? x.seq}">${esc(clean(x.n ?? x.name))}</a>`;
const hasImgF = seq => fs.existsSync(path.join(WEB, "img", seq + ".webp"));
const img = (seq, alt) => hasImgF(seq) ? `<img class="hero" src="/img/${seq}.webp" alt="${esc(alt)} 제품 사진" width="120" height="120">` : "";

// ── 준비: 일반약, 대표 브랜드, 분류 소속, 성분 색인
const OTC = DB.filter(x => x.o && x.i && x.i.length && !/수출용/.test(x.n));
const BYS = new Map(OTC.map(x => [x.s, x]));
const featured = new Set();
for (const c of CATS.categories) for (const b of c.brands) {
  const nb = b.replace(/\s+/g, "");
  const hit = OTC.filter(x => x.n.replace(/\s+/g, "").startsWith(nb)).sort((p, q) => p.n.length - q.n.length)[0];
  if (hit) featured.add(hit.s);
}
const catOf = new Map();
for (const c of CATS.categories) for (const x of OTC) if (inCategory(x, c.match)) push(catOf, x.s, c);
const ingrIndex = new Map();
for (const x of OTC) for (const s of new Set(rolesOf(x).ingr.map(i => i.short))) push(ingrIndex, s, x);
const ingrSlug = new Map([...ingrIndex.keys()].sort().map((k, i) => [k, i + 1]));
const ingrLink = s => (ingrIndex.get(s) || []).length >= 2 ? `<a href="/ingr/${ingrSlug.get(s)}">${esc(s)}</a>` : esc(s);

for (const d of ["drug", "cat", "ingr", "pair", "cmp", "suppair", "list"]) fs.rmSync(path.join(WEB, d), { recursive: true, force: true });

// ── 1) 제품 페이지
let nDrug = 0, nIdx = 0;
for (const x of OTC) {
  const c = card(x), r = Engine.same(x.s), name = clean(x.n), nm = short(x.n);
  const same = r.same.filter(s => s.seq !== x.s), variants = r.variants.filter(s => s.seq !== x.s);
  const index = featured.has(x.s) || hasImgF(x.s) || same.length >= 1;
  const cats = catOf.get(x.s) || [];
  const pairs = findPairing(x.a, x.i.map(i => i[1]));
  const ingTxt = c.ingr.map(i => `${i.short} ${amt(i)}`).join(" + ");
  const body = `
<div class="card top">${img(x.s, name)}<div>
  <p class="meta">${esc(x.c)} · 일반의약품 · ${esc(x.f || "")}</p>
  ${c.flags.length ? `<p>${c.flags.map(f => `<span class="chip warn">${esc(f)}</span>`).join(" ")}</p>` : ""}
  <p class="cta"><a class="btn" href="/?seq=${x.s}">앱에서 열기 · 약통 중복 체크</a> <a class="btn ghost" href="/?seq=${x.s}&amp;rv=1">💬 후기 요약</a> <a class="btn ghost" href="/go/price?q=${encodeURIComponent(x.n)}" rel="nofollow">💰 약국별 가격 ↗</a></p>
</div></div>
<h2>${esc(nm)} 성분과 함량</h2>
<table><tr><th>성분</th><th>함량</th><th>역할</th></tr>${c.ingr.map(i => `<tr><td>${ingrLink(i.short)}</td><td>${esc(amt(i))}</td><td>${esc(i.role || "-")}</td></tr>`).join("")}</table>
${x.b ? `<p class="meta">기준: ${esc(x.b)}</p>` : ""}
${x.d && x.d[2] ? `<h2>${esc(nm)} 복용법 (허가사항)</h2><p>${esc(x.d[2])}</p>` : ""}
<h2>${esc(josa(nm, "와", "과"))} 성분이 같은 약${same.length ? " " + same.length + "개" : ""}</h2>
${same.length ? `<p>성분·함량·제형이 똑같은 제품입니다. 같은 성분·같은 양이면 효과는 같다고 보는 것이 원칙이고, 가격 차이는 주로 브랜드·포장 단위·약국별 판매가에서 생깁니다.</p>
<ul class="grid">${same.slice(0, 60).map(s => `<li><a href="/drug/${s.seq}">${esc(clean(s.name))}</a> <span class="meta">${esc(s.company)}</span></li>`).join("")}</ul>${same.length > 60 ? `<p class="meta">외 ${same.length - 60}개</p>` : ""}`
    : `<p>성분·함량·제형이 완전히 같은 다른 일반의약품은 확인되지 않았습니다.</p>`}
${variants.length ? `<h3>같은 성분, 다른 함량·제형 ${variants.length}개</h3><ul class="grid">${variants.slice(0, 30).map(s => `<li><a href="/drug/${s.seq}">${esc(clean(s.name))}</a> <span class="meta">${esc(s.form)}</span></li>`).join("")}</ul>` : ""}
${pairs.length ? `<h2>${esc(nm)} 먹을 때 함께 주의할 것</h2>${pairs.map(p => p.avoid.map(a => `<div class="warn ${esc(a.level)}"><b>${esc(a.what)}</b> <span class="lv">${esc(a.level)}</span><div>${esc(a.why)}</div></div>`).join("")).join("")}` : ""}
${cats.length ? `<h2>같은 종류의 약 비교</h2><p>${cats.map(k => `<a href="/cat/${k.id}">${esc(k.title)} 브랜드별 성분 비교</a>`).join(" · ")}</p>` : ""}`;
  write(`drug/${x.s}.html`, page({
    url: `/drug/${x.s}`, index, title: `${nm} 성분·같은 성분 약${same.length ? " " + same.length + "개" : ""} 비교 | 성분노트`,
    desc: `${nm} 성분: ${ingTxt}. 성분이 같은 약 ${same.length}개, 복용법, 함께 주의할 것을 식약처 허가정보로 정리했습니다.`.slice(0, 155),
    h1: `${name} 성분과 같은 성분 약`,
    crumbs: [...(cats[0] ? [[cats[0].title, `/cat/${cats[0].id}`]] : []), [nm]],
    jsonld: { "@context": "https://schema.org", "@type": "Drug", name, manufacturer: { "@type": "Organization", name: x.c },
      activeIngredient: c.ingr.map(i => i.short).join(", "), prescriptionStatus: "OTC",
      ...(hasImgF(x.s) ? { image: `${BASE}/img/${x.s}.webp` } : {}) },
    body }));
  nDrug++; if (index) nIdx++;
}

// ── 2) 종류 페이지
for (const meta of CATS.categories) {
  const c = Engine.categoryById(meta.id);
  const parts = c.parts || [null];
  const body = `
<div class="card"><p>${esc(c.summary)}</p>${c.points.length ? `<ul>${c.points.map(p => `<li>${esc(p)}</li>`).join("")}</ul>` : ""}
<div class="warn 주의"><b>주의</b><div>${esc(c.cautions)}</div></div>
<p class="meta">약국 일반의약품 ${c.total}개 · 성분 조합 ${c.groupCount}가지 (식약처 허가정보 기준)</p>
<p class="cta"><a class="btn" href="/?cat=${c.id}">앱에서 사진과 함께 비교하기</a></p></div>
${parts.map((pt, pi) => {
    const bs = c.brands.filter(b => !c.parts || b.part === pi), gs = c.groups.filter(g => !c.parts || g.part === pi);
    const ht = c.howto && c.howto[pi];
    return `${pt ? `<h2 class="part">${esc(pt)}</h2>` : ""}${ht ? `<div class="card"><h3>${esc(ht.title)}</h3><ol>${ht.steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol><ul>${ht.tips.map(s => `<li>${esc(s)}</li>`).join("")}</ul><p class="meta">${esc(ht.src)}</p></div>` : ""}
${bs.length ? `<h2>많이 찾는 ${esc(pt || c.title)} 브랜드 성분 비교</h2><p class="meta">네이버 후기 글이 많은 순서(추천 순위 아님) · 1회 복용량 기준</p>
<table><tr><th>제품</th><th>주요 성분</th><th>특징</th></tr>${bs.map(b => `<tr><td><a href="/drug/${b.seq}">${esc(clean(b.name))}</a><div class="meta">${esc(b.company)}</div></td>
<td>${b.ingr.map(i => `${ingrLink(i.short)} ${esc(amt(i))}${i.role ? ` <span class="meta">(${esc(i.role)})</span>` : ""}`).join("<br>")}</td>
<td>${[...(b.badges || []).map(g => g.t), ...b.flags].map(t => `<span class="chip">${esc(t)}</span>`).join(" ")}</td></tr>`).join("")}</table>` : ""}
${gs.length ? `<h2>성분 조합별 ${esc(pt || c.title)}</h2>${gs.map(g => `<div class="card"><h3>${esc(g.key)} <span class="meta">${g.items.length}개 제품</span></h3>
<p>${g.roles.map(r => `<span class="chip">${esc(r)}</span>`).join(" ")}</p><p>${g.items.slice(0, 20).map(i => `<a href="/drug/${i.seq}">${esc(clean(i.name))}</a>`).join(" · ")}${g.items.length > 20 ? ` 외 ${g.items.length - 20}개` : ""}</p></div>`).join("")}` : ""}`;
  }).join("")}`;
  write(`cat/${c.id}.html`, page({
    url: `/cat/${c.id}`, title: `${c.title} 종류·브랜드별 성분 비교 (${c.total}개 제품) | 성분노트`,
    desc: `${c.title} 뭐가 다를까? ${c.brands.slice(0, 4).map(b => short(b.name)).join("·")} 등 브랜드별 주요 성분과 함량, 성분 조합별 제품 ${c.total}개를 비교했습니다.`.slice(0, 155),
    h1: `${c.title} 종류와 브랜드별 성분 비교`, crumbs: [[c.title]], body }));
}

// ── 3) 성분 페이지 (일반약 2개 이상에 든 성분)
let nIngr = 0;
for (const [s, xs] of ingrIndex) {
  if (xs.length < 2) continue;
  const single = xs.filter(x => new Set(rolesOf(x).ingr.map(i => i.short)).size === 1);
  const combo = xs.filter(x => !single.includes(x));
  const role = rolesOf(xs[0]).ingr.find(i => i.short === s)?.role;
  const body = `
<p>${esc(s)}${role ? `(${esc(role)})` : ""} 성분이 들어 있는 약국 일반의약품은 ${xs.length}개입니다. 단일 성분 제품 ${single.length}개, 다른 성분과 섞인 복합제 ${combo.length}개.</p>
<p class="meta">여러 약을 함께 먹으면 같은 성분이 겹칠 수 있습니다. <a href="/">성분노트 약통</a>에 담으면 겹치는 성분과 하루 합계를 확인할 수 있습니다.</p>
${single.length ? `<h2>${esc(s)} 단일 성분 제품</h2><ul class="grid">${single.slice(0, 80).map(x => `<li>${link(x)} <span class="meta">${esc(x.c)}</span></li>`).join("")}</ul>${single.length > 80 ? `<p class="meta">외 ${single.length - 80}개</p>` : ""}` : ""}
${combo.length ? `<h2>${esc(josa(s, "가", "이"))} 섞인 복합제</h2><ul class="grid">${combo.slice(0, 80).map(x => `<li>${link(x)}</li>`).join("")}</ul>${combo.length > 80 ? `<p class="meta">외 ${combo.length - 80}개</p>` : ""}` : ""}`;
  write(`ingr/${ingrSlug.get(s)}.html`, page({
    url: `/ingr/${ingrSlug.get(s)}`, index: xs.length >= 3,
    title: `${s} 들어간 약 ${xs.length}개 (일반의약품) | 성분노트`,
    desc: `${s} 성분이 든 약국 일반의약품 ${xs.length}개 목록. 단일 성분 ${single.length}개, 복합제 ${combo.length}개 — 같이 먹으면 겹치는지 확인하세요.`.slice(0, 155),
    h1: `${s} 들어간 약 (일반의약품 ${xs.length}개)`, crumbs: [[s]], body }));
  nIngr++;
}

// ── 4) 같이 먹기 페이지: 대표 브랜드끼리 — 겹침이 있는 조합 전부 + 자주 묻는 종류 상위 3개끼리
const F = [...featured].map(s => BYS.get(s)).filter(Boolean);
const pop = JSON.parse(fs.readFileSync(path.join(WEB, "data", "popularity.json"), "utf8")).counts || {};
const popOf = x => Math.max(0, ...Object.entries(pop).filter(([b]) => x.n.replace(/\s+/g, "").startsWith(b.replace(/\s+/g, ""))).map(([, v]) => v));
const COMMON = ["cold", "pain", "cough", "nose", "allergy", "digest", "stomach"];
const topCommon = new Set(COMMON.flatMap(id => F.filter(x => (catOf.get(x.s) || []).some(c => c.id === id)).sort((a, b) => popOf(b) - popOf(a)).slice(0, 3).map(x => x.s)));
let nPair = 0;
const pairLinks = new Map();
for (let i = 0; i < F.length; i++) for (let j = i + 1; j < F.length; j++) {
  const [a, b] = [F[i], F[j]].sort((p, q) => p.s.localeCompare(q.s));
  const W = Engine.check([{ type: "drug", seq: a.s }, { type: "drug", seq: b.s }]).warnings;
  if (!W.length && !(topCommon.has(a.s) && topCommon.has(b.s))) continue;
  const na = short(a.n), nb = short(b.n), ca = card(a), cb = card(b);
  const worst = W[0]?.level;
  const verdict = !W.length ? `<div class="ok">두 약 사이에 겹치는 성분이나 같은 계열 성분은 확인되지 않았습니다. 다만 개인 건강 상태·다른 복용 약에 따라 달라질 수 있으니 약사와 상담하세요.</div>`
    : W.map(w => `<div class="warn ${esc(w.level)}"><b>${esc(w.kind)}</b> <span class="lv">${esc(w.level)}</span><div>${esc(w.msg)}</div></div>`).join("");
  const body = `
${verdict}
<h2>두 약의 성분</h2>
<table><tr><th>${link(a)}</th><th>${link(b)}</th></tr><tr>
<td>${ca.ingr.map(i => `${ingrLink(i.short)} ${esc(amt(i))}`).join("<br>")}</td>
<td>${cb.ingr.map(i => `${ingrLink(i.short)} ${esc(amt(i))}`).join("<br>")}</td></tr></table>
<p class="meta">종합감기약에는 해열진통 성분(아세트아미노펜 등)이 들어 있는 경우가 많아, 진통제를 따로 먹으면 같은 성분을 두 번 먹게 될 수 있습니다. 함께 먹기 전 성분표를 확인하세요.</p>
<p class="cta"><a class="btn" href="/?seq=${a.s}">다른 약·영양제와 함께 확인하기</a></p>`;
  const slug = `${a.s}-${b.s}`;
  write(`pair/${slug}.html`, page({
    url: `/pair/${slug}`, title: `${na} ${nb} 같이 먹어도 되나? 성분 중복 확인 | 성분노트`,
    desc: `${josa(na, "와", "과")} ${josa(nb, "를", "을")} 함께 먹을 때 ${W.length ? `${worst} — ${W[0].kind}: ${W[0].msg}` : "겹치는 성분이 있는지"} 식약처 허가정보로 확인했습니다.`.slice(0, 155),
    h1: `${na} + ${nb} 같이 먹어도 될까?`, crumbs: [["같이 먹기 확인"]], body }));
  push(pairLinks, a.s, [slug, nb, worst]); push(pairLinks, b.s, [slug, na, worst]);
  nPair++;
}
for (const [seq, ls] of pairLinks) {
  const f = path.join(WEB, "drug", seq + ".html");
  const block = `<h2>${esc(josa(short(BYS.get(seq).n), "와", "과"))} 같이 먹어도 되나</h2><ul class="grid">${ls.map(([slug, n, w]) =>
    `<li><a href="/pair/${slug}">+ ${esc(n)}</a>${w ? ` <span class="chip warn">${esc(w)}</span>` : ""}</li>`).join("")}</ul>\n`;
  fs.writeFileSync(f, fs.readFileSync(f, "utf8").replace(`<p class="disc">`, block + `<p class="disc">`));
}

// ── 4-2) 같은 종류 인기 브랜드 1:1 성분 비교 (/cmp/{a}-{b}) — 사실 비교만, 우열·추천 표현 없음
let nCmp = 0;
const cmpSeen = new Set();
const ingrCell = b => b.ingr.map(i => `${ingrLink(i.short)} ${esc(amt(i))}${i.role ? ` <span class="meta">(${esc(i.role)})</span>` : ""}`).join("<br>");
const chipCell = b => [...(b.badges || []).map(g => g.t), ...b.flags].map(t => `<span class="chip">${esc(t)}</span>`).join(" ") || "-";
for (const meta of CATS.categories) {
  const c = Engine.categoryById(meta.id);
  const catLinks = [];
  (c.parts || [null]).forEach((pt, pi) => {
    const top = c.brands.filter(b => !c.parts || b.part === pi).slice(0, 5);
    for (let i = 0; i < top.length; i++) for (let j = i + 1; j < top.length; j++) {
      const [a, b] = [top[i], top[j]].sort((p, q) => p.seq.localeCompare(q.seq));
      const slug = `${a.seq}-${b.seq}`;
      if (cmpSeen.has(slug)) continue;
      cmpSeen.add(slug);
      const na = short(a.name), nb = short(b.name);
      const sa = new Set(a.ingr.map(x => x.short)), sb = new Set(b.ingr.map(x => x.short));
      const common = [...sa].filter(x => sb.has(x)), onlyA = [...sa].filter(x => !sb.has(x)), onlyB = [...sb].filter(x => !sa.has(x));
      const lead = `${common.length ? `공통 성분은 ${common.join(", ")}입니다.` : "두 제품에 겹치는 성분은 없습니다."}${onlyA.length ? ` ${na}에만 ${onlyA.join(", ")}이(가) 있습니다.` : ""}${onlyB.length ? ` ${nb}에만 ${onlyB.join(", ")}이(가) 있습니다.` : ""}`;
      const body = `
<div class="card"><p>${esc(pt || c.title)} 중 후기 글이 많은 <b>${esc(na)}</b>(${esc(a.company)})와 <b>${esc(nb)}</b>(${esc(b.company)})의 성분과 함량을 식약처 허가정보로 나란히 놓았습니다. 어느 쪽이 낫다는 뜻은 아닙니다.</p>
<p>${common.length ? `공통 성분: <b>${common.map(ingrLink).join(", ")}</b>` : "두 제품에 <b>겹치는 성분이 없습니다</b>."}</p>
${onlyA.length ? `<p>${esc(na)}에만 있는 성분: ${onlyA.map(ingrLink).join(", ")}</p>` : ""}
${onlyB.length ? `<p>${esc(nb)}에만 있는 성분: ${onlyB.map(ingrLink).join(", ")}</p>` : ""}
<p class="cta"><a class="btn" href="/?seq=${a.seq}">앱에서 같은 성분 약 찾기</a> <a href="/cat/${c.id}">${esc(c.title)} 전체 비교 보기</a></p></div>
<h2>성분·함량 비교</h2>
<table><tr><th>항목</th><th>${link(a)}</th><th>${link(b)}</th></tr>
<tr><td>제조사</td><td>${esc(a.company)}</td><td>${esc(b.company)}</td></tr>
<tr><td>성분·함량</td><td>${ingrCell(a)}</td><td>${ingrCell(b)}</td></tr>
<tr><td>특징</td><td>${chipCell(a)}</td><td>${chipCell(b)}</td></tr>
<tr><td>용법</td><td>${esc(a.dosage || "-")}</td><td>${esc(b.dosage || "-")}</td></tr></table>`;
      write(`cmp/${slug}.html`, page({
        url: `/cmp/${slug}`, title: `${na} vs ${nb} 성분 차이 비교 | 성분노트`,
        desc: `${josa(na, "와", "과")} ${nb} 뭐가 다를까? ${lead}`.slice(0, 155),
        h1: `${na} vs ${nb} 성분 비교`, crumbs: [[c.title, `/cat/${c.id}`], [`${na} vs ${nb}`]],
        jsonld: { "@context": "https://schema.org", "@type": "FAQPage", mainEntity: [{ "@type": "Question", name: `${josa(na, "와", "과")} ${nb} 성분 차이는?`, acceptedAnswer: { "@type": "Answer", text: lead } }] },
        body }));
      catLinks.push([slug, `${na} vs ${nb}`]);
      nCmp++;
    }
  });
  if (catLinks.length) {
    const cf = path.join(WEB, "cat", `${c.id}.html`);
    const block = `<h2>인기 브랜드 1:1 성분 비교</h2><ul class="grid">${catLinks.map(([s, t]) => `<li><a href="/cmp/${s}">${esc(t)}</a></li>`).join("")}</ul>\n`;
    fs.writeFileSync(cf, fs.readFileSync(cf, "utf8").replace(`<p class="disc">`, block + `<p class="disc">`));
  }
}

// ── 4-3) 약 ↔ 영양제·음식 궁합 페이지 (/suppair/{id}) — rules.json의 pairing 규칙 그대로
let nSuppPair = 0;
const suppPairLinks = [];
const EVID = "근거 표시: 강함=허가 첨부문서·진료지침 수준, 보통=여러 연구, 약함=일부 보고.";
for (const r of RULES.pairing || []) {
  const matched = DB.filter(x => x.i && x.i.length && !/수출용|주사/.test(x.n) &&
    ((r.match.atc || []).some(a => (x.a || "").startsWith(a)) || (r.match.ingr || []).some(k => x.i.some(i => String(i[1] || "").includes(k))))).slice(0, 24);
  const dep = r.deplete || [], avd = r.avoid || [], inf = r.info || [];
  const nut = d => `<div class="card"><b>${esc(d.nutrient)}</b> <span class="chip">근거 ${esc(d.evidence)}</span><p>${esc(d.why)}</p></div>`;
  const body = `
<div class="card"><p><b>${esc(r.title)}</b>을(를) 먹을 때 함께 조심할 영양제·음식과, 오래 먹으면 부족해지기 쉬운 영양소를 허가 첨부문서 등을 바탕으로 정리했습니다.</p>
${r.note ? `<p>${esc(r.note)}</p>` : ""}
<p class="cta"><a class="btn" href="/#box">내 약통에서 영양제와 함께 확인하기</a></p></div>
${avd.length ? `<h2>함께 먹을 때 조심할 것</h2>${avd.map(a => `<div class="warn ${esc(a.level)}"><b>${esc(a.what)}</b> <span class="lv">${esc(a.level)}</span><div>${esc(a.why)}</div></div>`).join("")}` : ""}
${dep.length ? `<h2>오래 먹으면 부족해지기 쉬운 영양소</h2>${dep.map(nut).join("")}` : ""}
${inf.length ? `<h2>함께 살펴볼 영양소</h2>${inf.map(nut).join("")}` : ""}
${dep.length || inf.length ? `<p class="meta">${EVID} 영양제를 새로 시작하기 전에 의사·약사와 상의하세요.</p>` : ""}
${matched.length ? `<h2>이 성분이 든 의약품 예시</h2><ul class="grid">${matched.map(x => `<li><a href="${x.o ? `/drug/${x.s}` : `/rx/${x.s}`}">${esc(clean(x.n))}</a> <span class="meta">${x.o ? "일반" : "전문"}</span></li>`).join("")}</ul>` : ""}`;
  const ans = [avd.length ? `조심할 조합: ${avd.map(a => `${a.what}(${a.level})`).join(", ")}.` : "", dep.length ? `부족해지기 쉬운 영양소: ${dep.map(d => d.nutrient).join(", ")}.` : "", r.note || ""].filter(Boolean).join(" ");
  write(`suppair/${r.id}.html`, page({
    url: `/suppair/${r.id}`, title: `${r.title} 같이 먹으면 안 되는 영양제·음식 | 성분노트`,
    desc: `${r.title} 복용 중 조심할 영양제·음식과 부족해지기 쉬운 영양소. ${ans}`.slice(0, 155),
    h1: `${r.title}과(와) 영양제·음식`, crumbs: [["약·영양제 궁합", "/list/"], [r.title]],
    jsonld: ans ? { "@context": "https://schema.org", "@type": "FAQPage", mainEntity: [{ "@type": "Question", name: `${r.title} 먹을 때 같이 먹으면 안 되는 영양제는?`, acceptedAnswer: { "@type": "Answer", text: ans } }] } : null,
    body }));
  suppPairLinks.push([r.id, r.title]);
  nSuppPair++;
}

// ── 5) 허브(목록) 페이지: 크롤러가 모든 제품에 닿도록
const CHO = "ㄱㄱㄴㄷㄷㄹㅁㅂㅂㅅㅅㅇㅈㅈㅊㅋㅌㅍㅎ";
const initial = n => { const c = n.charCodeAt(0) - 0xac00; return c >= 0 && c < 11172 ? CHO[Math.floor(c / 588)] : "기타"; };
const byInitial = new Map();
for (const x of OTC) push(byInitial, initial(clean(x.n)), x);
const keys = [...byInitial.keys()].sort();
keys.forEach((k, i) => write(`list/${i + 1}.html`, page({
  url: `/list/${i + 1}`, title: `일반의약품 성분 목록 '${k}' (${byInitial.get(k).length}개) | 성분노트`,
  desc: `'${k}'로 시작하는 약국 일반의약품 ${byInitial.get(k).length}개의 성분·같은 성분 약 정보.`, h1: `일반의약품 목록: ${k}`,
  crumbs: [["전체 목록", "/list/"], [k]],
  body: `<p>${keys.map((kk, j) => `<a href="/list/${j + 1}">${esc(kk)}</a>`).join(" · ")}</p><ul class="grid">${byInitial.get(k).sort((a, b) => a.n.localeCompare(b.n, "ko")).map(x => `<li>${link(x)}</li>`).join("")}</ul>` })));
write(`list/index.html`, page({
  url: `/list/`, title: "약국 일반의약품 전체 성분 목록 | 성분노트", desc: `약국 일반의약품 ${OTC.length}개의 성분과 같은 성분 약을 가나다순으로 찾아보세요.`,
  h1: "일반의약품 전체 목록", crumbs: [["전체 목록"]],
  body: `<h2>종류별 비교</h2><p>${CATS.categories.map(c => `<a href="/cat/${c.id}">${esc(c.title)}</a>`).join(" · ")}</p>
<h2>약 ↔ 영양제·음식 궁합</h2><p>${suppPairLinks.map(([id, t]) => `<a href="/suppair/${id}">${esc(t)}</a>`).join(" · ")}</p>
<h2>가나다순</h2><p>${keys.map((k, j) => `<a href="/list/${j + 1}">${esc(k)} (${byInitial.get(k).length})</a>`).join(" · ")}</p>` }));

// ── 6) sitemap / robots
// 처방약 페이지(/rx/…)는 서버가 요청 때 만듦(src/rx.js) — 사이트맵에만 올린다
for (const x of DB) if (!x.o && x.i && x.i.length && !/수출용/.test(x.n)) sitemap.push(`/rx/${x.s}`);
sitemap.unshift("/");
fs.writeFileSync(path.join(WEB, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${sitemap.map(u => `<url><loc>${BASE}${u}</loc><lastmod>${TODAY}</lastmod></url>`).join("\n")}
</urlset>
`);
fs.writeFileSync(path.join(WEB, "robots.txt"), `User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /go/\n\nSitemap: ${BASE}/sitemap.xml\n`);
console.log({ drugPages: nDrug, drugIndexed: nIdx, cats: CATS.categories.length, ingrPages: nIngr, pairPages: nPair, cmpPages: nCmp, suppPairPages: nSuppPair, lists: keys.length, sitemap: sitemap.length });
