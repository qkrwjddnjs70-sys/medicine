// 처방약(전문의약품) 페이지 /rx/<품목코드> — 2만여 개라 정적 파일 대신 요청 때 만든다(무료 플랜 파일 수 2만 개 한도).
// 데이터: web/data/rx/<품목코드 앞 6자리>.json (build_rx.py --pack). 식약처 허가 원문 그대로, 후기·가격·추천은 넣지 않는다.
const BASE = "https://medicine.qkrwjddnjs70.workers.dev";
const UNIT = { "밀리그램": "mg", "그램": "g", "마이크로그램": "μg", "밀리리터": "mL", "국제단위": "IU" };
const DISC = "식약처 의약품 허가정보(의약품안전나라)를 정리한 참고 정보이며 진단·처방이나 특정 제품 추천이 아닙니다. 처방약은 의사가 정한 대로 복용하고, 궁금한 점은 의사·약사와 상담하세요.";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clean = n => n.replace(/\(.*?\)|\[.*?\]/g, "").trim();
const para = s => esc(s).replace(/\n/g, "<br>");
const amt = i => i[3] != null ? `${i[3]}${UNIT[i[4]] || i[4] || ""}` : i[2] != null ? `${+i[2].toFixed(4)}mg` : "";

export async function handleRx(request, env, ctx) {
  const url = new URL(request.url);
  const seq = url.pathname.split("/")[2] || "";
  if (!/^\d{9}$/.test(seq)) return new Response("not found", { status: 404 });
  const cache = caches.default, ck = new Request(`${BASE}/rx/${seq}?v=1`);
  const hit = await cache.match(ck);
  if (hit) return hit;
  const r = await env.ASSETS.fetch(new Request(`${url.origin}/data/rx/${seq.slice(0, 6)}.json`));
  const d = r.ok ? (await r.json())[seq] : null;
  if (!d) return new Response("<!doctype html><meta charset=utf-8><p>정보를 찾지 못했어요. <a href=\"/\">성분노트로</a>", { status: 404, headers: { "content-type": "text/html; charset=utf-8" } });
  const name = clean(d.n), ingTxt = (d.i || []).map(i => `${i[1]} ${amt(i)}`).join(" + ");
  const body = `
<div class="card top"><div>
  <p class="meta">${esc(d.c)} · 전문의약품(처방약) · ${esc(d.f || "")}</p>
  <p class="cta"><a class="btn" href="/?seq=${seq}">앱에서 열기 · 영양제·다른 약과 겹치는지 확인</a></p>
</div></div>
<h2>${esc(name)} 성분과 함량</h2>
${(d.i || []).length ? `<table><tr><th>성분</th><th>함량</th></tr>${d.i.map(i => `<tr><td>${esc(i[1])}</td><td>${esc(amt(i))}</td></tr>`).join("")}</table>${d.b ? `<p class="meta">기준: ${esc(d.b)}</p>` : ""}` : "<p>허가정보에 주성분 함량 표시가 없습니다.</p>"}
${d.chart ? `<h2>모양</h2><p>${esc(d.chart)}</p>` : ""}
${d.ee ? `<h2>${esc(name)} 효능·효과 (허가사항)</h2><p>${para(d.ee)}</p>` : ""}
${d.ud ? `<h2>${esc(name)} 용법·용량 (허가사항)</h2><p>${para(d.ud)}</p><p class="meta">실제 복용량은 처방전을 따르세요.</p>` : ""}
<h2>성분·함량·제형이 같은 약${d.st ? " " + d.st + "개" : ""}</h2>
${d.st ? `<p>약국에서 받은 약 이름이 처방전과 달라도 성분·함량이 같은 다른 회사 제품인 경우가 많습니다. 어떤 제품으로 지을지는 의사·약사가 정하니 스스로 바꾸지 마세요.</p>
<ul class="grid">${d.sm.map(([s, n, o]) => `<li><a href="/${o ? "drug" : "rx"}/${s}">${esc(clean(n))}</a>${o ? ` <span class="meta">일반약</span>` : ""}</li>`).join("")}</ul>${d.st > d.sm.length ? `<p class="meta">외 ${d.st - d.sm.length}개</p>` : ""}`
    : "<p>성분·함량·제형이 완전히 같은 다른 제품은 확인되지 않았습니다.</p>"}
<h2>사용상 주의사항</h2><p>먹으면 안 되는 사람, 함께 먹으면 안 되는 약 등 주의사항 전문은 식약처 <a href="https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq=${seq}" rel="nofollow noopener" target="_blank">의약품안전나라 원문 ↗</a>에서 확인하세요.</p>`;
  const title = `${name} 성분·효능·같은 성분 약 | 성분노트`;
  const desc = `${name}(${d.c}) 성분: ${ingTxt || "허가정보 참고"}. 효능·용법(허가사항)과 성분이 같은 약 ${d.st || 0}개를 식약처 허가정보로 정리했습니다.`.slice(0, 155);
  const jsonld = { "@context": "https://schema.org", "@type": "Drug", name, manufacturer: { "@type": "Organization", name: d.c },
    activeIngredient: (d.i || []).map(i => i[1]).join(", "), prescriptionStatus: "PrescriptionOnly" };
  const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(desc)}">
<link rel="canonical" href="${BASE}/rx/${seq}">
<meta property="og:title" content="${esc(title)}"><meta property="og:description" content="${esc(desc)}">
<meta property="og:type" content="article"><meta property="og:url" content="${BASE}/rx/${seq}"><meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="성분노트"><meta property="og:image" content="${BASE}/og.png"><meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>
<link rel="stylesheet" href="/static.css">
</head><body>
<header><a class="logo" href="/">성분노트</a><span>같은 성분 · 중복 체크</span><a class="hl" href="/list/">전체 목록</a></header>
<main>
<nav class="crumb"><a href="/">홈</a> › 처방약 › ${esc(name)}</nav>
<h1>${esc(name)} 성분·효능과 같은 성분 약</h1>
${body}
<p class="disc">${DISC}</p>
</main>
<footer>식약처 허가정보 기반 · <a href="/">성분노트 앱에서 약통 중복 체크하기</a></footer>
</body></html>`;
  const res = new Response(html, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=86400" } });
  ctx.waitUntil(cache.put(ck, res.clone()));
  return res;
}
