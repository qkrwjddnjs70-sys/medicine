// GET /go/shop?q=제품명&brand=브랜드 → 네이버 판매페이지(네이버+스토어·스마트스토어·브랜드스토어 상품 상세)로 302.
// 네이버 쇼핑 검색 API는 없어져서(SE05) 웹문서 검색 API로 상품 상세 주소를 찾는다.
// 제목에 제품명이 통째로 들어 있는 결과만 받는다(비슷한 다른 제품·묶음으로 보내지 않기). 못 찾으면 네이버쇼핑 검색 결과로.
// 찾은 주소는 7일, 폴백은 1일 캐시. 이동 대상은 naver.com 상품 상세 주소로만 제한(오픈 리다이렉트 방지).

const FALLBACK = q => "https://search.shopping.naver.com/search/all?query=" + encodeURIComponent(q);
const strip = s => (s || "").replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, " ").replace(/\s+/g, " ").trim();
const norm = s => strip(s).replace(/\(.*?\)|\[.*?\]/g, "").replace(/[\s\-_·,/+&:.()[\]]/g, "").toLowerCase();
const DETAIL = /^https:\/\/(shopping\.naver\.com\/(logistics|window-products\/[a-z]+)\/products\/\d+|shopping\.naver\.com\/window-products\/[a-z]+\/\d+|(smartstore|brand)\.naver\.com\/[\w-]+\/products\/\d+)/i;
const BUNDLE = /세트|선물|쇼핑백|증정|기획|\d\s*개|\d\s*[xX×]\s*\d|1\+1/;

function score(title, url, q, brand) {
  if (!DETAIL.test(url)) return -1;
  const t = strip(title).replace(/^.*?스토어\s*:\s*(상품상세\s*:\s*)?/, "");   // 'N배송 : 네이버+ 스토어 : ' 머리말 제거
  const nt = norm(t), nq = norm(q);
  const at = nt.indexOf(nq);
  if (nq.length < 2 || at < 0) return -1;
  if (/[가-힣]/.test(nt[at + nq.length] || "")) return -1;          // '루테인' 뒤에 '지아잔틴'처럼 이어지면 다른 제품
  const nb = norm(brand || "");
  const branded = nb && (nq.includes(nb) || nt.includes(nb));
  if (!branded && nq.length < 5) return -1;                          // '엘레나'처럼 짧은 이름은 브랜드까지 맞아야
  let sc = 100 - Math.min(40, (nt.length - nq.length) * 0.8);   // 제품명 외 군더더기가 적을수록
  if (branded) sc += 5;
  if (BUNDLE.test(t)) sc -= 25;                                   // 단품 우선
  return sc;
}

async function searchWeb(env, q, brand) {
  const query = `${brand && !norm(q).includes(norm(brand)) ? brand + " " : ""}${q} 스마트스토어`;
  const r = await fetch(`https://openapi.naver.com/v1/search/webkr.json?display=30&query=${encodeURIComponent(query)}`, {
    headers: { "X-Naver-Client-Id": env.NAVER_CLIENT_ID, "X-Naver-Client-Secret": env.NAVER_CLIENT_SECRET },
  });
  if (!r.ok) return null;
  const d = await r.json();
  let best = null, bestSc = 0;
  for (const it of d.items || []) {
    const sc = score(it.title, it.link || "", q, brand);
    if (sc > bestSc) { bestSc = sc; best = it.link; }
  }
  return best;
}

export async function handleShop(request, env, ctx) {
  const sp = new URL(request.url).searchParams;
  const q = (sp.get("q") || "").trim().slice(0, 80);
  const brand = (sp.get("brand") || "").trim().slice(0, 30);
  if (q.length < 2) return Response.redirect("https://shopping.naver.com/", 302);

  const cache = caches.default;
  const key = new Request(`https://cache.local/__shop/v1?q=${encodeURIComponent(q)}&b=${encodeURIComponent(brand)}`);
  const hit = await cache.match(key);
  if (hit) return Response.redirect(await hit.text(), 302);

  let target = null;
  if (env.NAVER_CLIENT_ID && env.NAVER_CLIENT_SECRET) {
    try { target = await searchWeb(env, q, brand); } catch {}
  }
  const dest = target || FALLBACK(q);
  ctx.waitUntil(cache.put(key, new Response(dest, { headers: { "cache-control": `public, max-age=${target ? 604800 : 86400}` } })));
  return Response.redirect(dest, 302);
}
