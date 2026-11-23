// GET /go/price?q=제품명 — 발키리(약국 영수증 인증 가격) 검색으로 302 이동.
// 발키리 검색은 '판시딜캡슐'처럼 정식명을 못 찾고 '판시딜'은 찾는 식이라, 이름을 점점 줄여가며
// 결과가 있는 첫 검색어로 보낸다. 판정 결과는 Cache API에 30일 저장.

const SEARCH = t => "https://barkiri.com/search?term=" + encodeURIComponent(t);

function candidates(name) {
  let b = name.split("/")[0].replace(/\(.*?\)|\[.*?\]|[()]/g, "")
    .replace(/\d+(\.\d+)?\s*(밀리그램|밀리그람|mg|ml|밀리리터|그램|%)/gi, "").trim();
  const out = [];
  const push = t => { t = t.trim(); if (t.length >= 2 && !out.includes(t)) out.push(t); };
  push(b);
  b = b.replace(/(이알서방정|서방정|연질캡슐|장용캡슐|경질캡슐|장용정|츄어블정|필름코팅정|발포정|내복액|현탁액|건조시럽|시럽|캡슐|캅셀|과립|에어로졸|분무액|분무제|나잘스프레이|스프레이|비강분무|비강|패취|정|산|액)+$/, "");
  push(b);
  const noDigits = b.replace(/\d+.*$/, "");          // '탁센400이부프로펜' → '탁센'
  push(noDigits);
  for (let t = noDigits; t.length > 3; ) { t = t.slice(0, -1); push(t); }   // '듀락칸이지' → '듀락칸이' → '듀락칸'
  return out.slice(0, 6);
}

async function hasResults(term) {
  const r = await fetch(SEARCH(term), { headers: { "user-agent": "Mozilla/5.0 (compatible; seongbunnote/1.0)" } });
  if (!r.ok) return false;
  // 발키리는 '클라리'에 '클라펜'을 내주는 식의 느슨한 검색이라, 상품명(img alt)에 검색어가 실제로 들어간 결과만 인정
  const html = await r.text(), key = term.replace(/\s+/g, "");
  const names = [...html.matchAll(/href="\/products\/p\d+"[^]*?<img alt="([^"]*)"/g)].map(m => m[1].replace(/\s+/g, ""));
  return names.some(n => n.includes(key));
}

export async function handlePrice(request, env, ctx) {
  const q = (new URL(request.url).searchParams.get("q") || "").slice(0, 60);
  const cand = candidates(q);
  if (!cand.length) return Response.redirect("https://barkiri.com/", 302);
  const cache = caches.default;
  const key = new Request("https://cache.local/__price/v2?q=" + encodeURIComponent(q));
  const hit = await cache.match(key);
  if (hit) return Response.redirect(await hit.text(), 302);
  let target = SEARCH(cand[cand.length > 1 ? 1 : 0]);
  for (const t of cand) {
    try { if (await hasResults(t)) { target = SEARCH(t); break; } } catch (e) { break; }
  }
  ctx.waitUntil(cache.put(key, new Response(target, { headers: { "cache-control": "public, max-age=2592000" } })));
  return Response.redirect(target, 302);
}
