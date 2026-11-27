// GET /api/reviews?q=제품명 — 네이버 블로그·카페 글(공식 검색 API) 수집 → Workers AI로 요약
// 키: NAVER_CLIENT_ID / NAVER_CLIENT_SECRET (Worker Secret). 요약: env.AI (Workers AI 바인딩, 키 불필요)
// 결과는 Cache API로 7일 캐시(요약 성공 결과만).

const MODELS = ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-4-scout-17b-16e-instruct",
  "@cf/mistralai/mistral-small-3.1-24b-instruct", "@cf/google/gemma-3-12b-it"];
const AD = /원고료|소정의|협찬|제공받아|제공 받아|체험단|무상으로|업체로부터|광고 ?포함|수수료를 지급/;
const strip = s => (s || "").replace(/<[^>]+>/g, "").replace(/&quot;/g, '"').replace(/&amp;/g, "&")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&#39;/g, "'").replace(/\s+/g, " ").trim();

// '타이레놀정500밀리그람(아세트아미노펜)' → '타이레놀정'
export function cleanName(n) {
  return n.replace(/\(.*?\)|\[.*?\]/g, "").replace(/\d+(\.\d+)?\s*(밀리그램|밀리그람|mg|ml|밀리리터|그램)/gi, "")
    .replace(/\d+$/, "").trim();
}

function json(obj, ok = true) {
  return new Response(JSON.stringify(obj), { headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": ok ? "public, max-age=3600" : "no-store" } });
}

async function naver(env, kind, query) {
  const u = `https://openapi.naver.com/v1/search/${kind}.json?display=30&sort=sim&query=${encodeURIComponent(query)}`;
  const r = await fetch(u, { headers: { "X-Naver-Client-Id": env.NAVER_CLIENT_ID, "X-Naver-Client-Secret": env.NAVER_CLIENT_SECRET } });
  if (!r.ok) throw new Error(`naver ${kind} ${r.status}`);
  const d = await r.json();
  return (d.items || []).map(x => ({
    kind: kind === "blog" ? "블로그" : "카페",
    title: strip(x.title), text: strip(x.description), link: x.link,
    date: x.postdate ? `${x.postdate.slice(0, 4)}.${x.postdate.slice(4, 6)}` : "",
    source: strip(x.bloggername || x.cafename || ""),
  }));
}

const PROMPT = (name, posts) => `아래는 네이버 블로그·카페에서 '${name}'을(를) 언급한 글의 제목과 앞부분입니다.
이 글들에서 사람들이 실제로 이야기하는 내용을 한국어로 요약하세요.

규칙:
- 글에 적힌 내용만 쓰고, 지어내지 마세요. 효능을 단정하지 말고 "~라는 후기가 많다"처럼 전하는 말투로 쓰세요.
- 제품을 추천하거나 복용을 권하지 마세요. 의학적 판단도 하지 마세요.
- '${name}'과 상관없는 글(동명 다른 상품, 단순 나열)은 무시하세요.
- 사용자가 직접 겪은 경험(효과 체감, 맛·크기·삼키기, 가격, 졸림 등)만 담으세요.
  약 설명서·허가사항 같은 일반 정보("임산부 주의", "의사와 상담", "일반의약품이라 처방 없이 구매")는 넣지 마세요.
- 모든 항목은 글 목록에 그 내용이 실제로 적혀 있을 때만 쓰세요. 흔히 알려진 부작용이라도 글에 없으면 쓰지 마세요.
- side에는 약을 먹고 '새로 생긴' 불편(졸림, 속쓰림 등)만 넣으세요. 약을 먹은 이유인 증상(두통·몸살·기침 등)은 부작용이 아닙니다.
- 짧게 쓰세요. 항목은 각 20자 이내의 명사형("다음날 멍함", "알약이 큼")으로. 글에 근거가 없으면 빈 배열로 두세요.

아래 JSON 형식으로만 답하세요:
{"overview":"후기 전체 분위기 2문장, 100자 이내","good":["자주 나온 좋은 경험(최대 4개)"],"bad":["자주 나온 아쉬운 점·불편(최대 4개)"],"side":["후기에 나온 부작용 경험(최대 4개)"],"tips":["복용 시점·방법 등 사람들이 공유한 팁(최대 3개)"],"relevant":관련있는 글 수}

글 목록:
${posts.map((p, i) => `${i + 1}. [${p.kind}${p.ad ? "·광고의심" : ""}] ${p.title} — ${p.text}`).join("\n")}`;

function parseJson(s) {
  if (s && typeof s === "object") return s;
  const m = String(s || "").match(/\{[\s\S]*\}/);
  if (!m) return null;
  try { return JSON.parse(m[0]); } catch { return null; }
}

export async function summarize(env, name, posts) {
  for (const model of MODELS) {
    try {
      const r = await env.AI.run(model, {
        messages: [{ role: "user", content: PROMPT(name, posts) }], max_tokens: 900, temperature: 0.2 });
      const out = parseJson(r.response ?? r);
      // 모델이 가끔 일본어·중국어로 답한다(탁센 사례) → 화면에서 다 지워져 빈 요약이 되므로 다음 모델로
      if (out && /[぀-ヿ一-鿿]{3,}/.test([out.overview, ...(out.good || []), ...(out.bad || [])].join(" "))) continue;
      if (out && out.overview) {
        const list = (a, n) => (Array.isArray(a) ? a : []).map(String).filter(t => t && t.length <= 40 && !/^(없음|없다|해당 ?없음|-)$/.test(t.trim()) && !/[぀-ヿ一-鿿]/.test(t)).slice(0, n);
        return { overview: String(out.overview).slice(0, 220), good: list(out.good, 4), bad: list(out.bad, 4),
          side: list(out.side, 4), tips: list(out.tips, 3), relevant: out.relevant, model };
      }
    } catch (e) { /* 다음 모델로 */ }
  }
  return null;
}

export async function handleReviews(request, env, ctx) {
  const q = new URL(request.url).searchParams.get("q") || "";
  const name = cleanName(q).slice(0, 40);
  if (name.length < 2) return json({ error: "제품명이 너무 짧습니다." }, false);
  const searchUrl = `https://search.naver.com/search.naver?ssc=tab.blog.all&query=${encodeURIComponent(name + " 후기")}`;
  if (!env.NAVER_CLIENT_ID || !env.NAVER_CLIENT_SECRET)
    return json({ name, ready: false, searchUrl }, false);

  const cache = caches.default;
  const cacheKey = new Request(`https://cache.local/__reviews/v7?q=${encodeURIComponent(name)}`);
  const hit = await cache.match(cacheKey);
  if (hit) return hit;

  let posts;
  try {
    const [b, c] = await Promise.all([naver(env, "blog", `${name} 후기`), naver(env, "cafearticle", `${name} 후기`)]);
    const seen = new Set();
    posts = [...b, ...c].filter(p => p.text && !seen.has(p.link) && seen.add(p.link));
  } catch (e) {
    return json({ name, ready: true, searchUrl, error: "네이버 검색을 불러오지 못했습니다." }, false);
  }
  // 관련 글만: 제품명의 모든 낱말(공백 무시)이 제목·본문에 들어간 글. '광동 비타민D' 검색에 '광동 오메가3' 글이 섞이는 것 방지
  const sq = t => t.replace(/\s+/g, "").toLowerCase();
  const whole = sq(name);
  const strict = posts.filter(p => sq(p.title + " " + p.text).includes(whole));
  posts = strict;  // 다른 제품 글로 요약을 지어내느니, 직접 다룬 글이 적으면 요약을 건너뛴다
  posts.forEach(p => p.ad = AD.test(p.title + " " + p.text));
  const summary = posts.length >= 3 && env.AI ? await summarize(env, name, posts.slice(0, 50)) : null;
  const body = JSON.stringify({ name, ready: true, searchUrl, count: posts.length,
    adCount: posts.filter(p => p.ad).length, summary,
    posts: posts.slice(0, 12).map(({ kind, title, link, date, source, ad }) => ({ kind, title, link, date, source, ad })),
    at: new Date().toISOString().slice(0, 10) });
  const h = cc => ({ headers: { "content-type": "application/json; charset=utf-8", "cache-control": cc } });
  if (summary) ctx.waitUntil(cache.put(cacheKey, new Response(body, h("public, max-age=604800"))));
  return new Response(body, h(summary ? "public, max-age=86400" : "no-store"));
}
