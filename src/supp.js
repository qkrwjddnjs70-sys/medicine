// GET /api/supp?q=비타민D — 식품안전나라 OpenAPI I0030 프록시 (src/worker.js에서 호출)
// 인증키(FOODSAFETY_API_KEY)는 Worker Secret으로만 보관.
// supp.py의 라벨 '표시량' 파서 JS 이식. 응답은 Cache API로 캐시.

const NAME_ALIAS = { "셀렌": "셀레늄", "비타민D3": "비타민D", "나이아신아마이드": "나이아신", "철분": "철" };
const SKIP = /성상|대장균|붕해|납|카드뮴|수은|비소|세균|수분|산가|과산화물가/;
const STD_UNIT = { "비타민D": "μg", "비타민A": "μg", "엽산": "μg", "셀레늄": "μg", "비타민C": "mg", "비타민E": "mg",
  "비타민B6": "mg", "나이아신": "mg", "아연": "mg", "철": "mg", "칼슘": "mg", "마그네슘": "mg" };
const LINE = /^([^:：]+?)\s*[:：]\s*(?:표시량\s*\(?)?\s*([\d,]+(?:\.\d+)?)\s*([a-zA-Zμ㎍㎎][a-zA-Z\-α ]{0,8}?)\s*\//;

function normName(n) {
  n = n.replace(/\s+/g, "").replace(/^(\(\d+\)|[\d.)\-·•①-⑳])+/, "").replace(/\(.*?\)$/, "");
  return NAME_ALIAS[n] || n;
}

function normAmount(name, amt, unit) {
  const u = unit.toLowerCase().replace(/ /g, "");
  let v, su;
  if (/^(ug|μg|㎍|mcg)/.test(u)) [v, su] = [amt, "μg"];
  else if (/^(mg|㎎)/.test(u)) [v, su] = [amt, "mg"];
  else if (/^g/.test(u)) [v, su] = [amt * 1000, "mg"];
  else if (/^iu/.test(u)) {
    const conv = { "비타민D": [1 / 40, "μg"], "비타민A": [0.3, "μg"], "비타민E": [0.67, "mg"] }[name];
    if (!conv) return null;
    [v, su] = [amt * conv[0], conv[1]];
  } else return null;
  const std = STD_UNIT[name];
  if (std === "μg" && su === "mg") [v, su] = [v * 1000, "μg"];
  else if (std === "mg" && su === "μg") [v, su] = [v / 1000, "mg"];
  return [Math.round(v * 10000) / 10000, su];
}

function parseLabel(stdr) {
  const out = {};
  for (let line of (stdr || "").split(/[\r\n]+/)) {
    line = line.trim();
    if (!line || line.includes("이하") || line.includes("/kg") || SKIP.test(line.split(":")[0])) continue;
    const m = line.match(LINE);
    if (!m) continue;
    const name = normName(m[1]);
    if (!name || name.length > 20) continue;
    const r = normAmount(name, parseFloat(m[2].replace(/,/g, "")), m[3]);
    if (r) out[name] = { amount: r[0], unit: r[1] };
  }
  return out;
}

const json = (obj, status = 200) => new Response(JSON.stringify(obj), {
  status, headers: { "content-type": "application/json; charset=utf-8",
    "cache-control": (obj.items || []).length ? "public, max-age=3600" : "no-store" } });

export async function handleSupp(request, env, ctx) {
  const q = (new URL(request.url).searchParams.get("q") || "").trim();
  const key = env.FOODSAFETY_API_KEY || "sample";
  if (q.length < 2) return json({ items: [], limited: key === "sample" });

  const cache = caches.default;
  const cacheKey = new Request(new URL(request.url).origin + "/__supp_cache/v2?q=" + encodeURIComponent(q));
  const hit = await cache.match(cacheKey);
  if (hit) return hit;

  const end = key === "sample" ? 5 : 100;
  const url = `http://openapi.foodsafetykorea.go.kr/api/${key}/I0030/json/1/${end}/PRDLST_NM=${encodeURIComponent(q)}`;
  let rows = [];
  try {
    const r = await fetch(url);
    rows = ((await r.json()).I0030 || {}).row || [];
  } catch (e) {
    return json({ items: [], limited: key === "sample", error: "식품안전나라 응답 오류" }, 502);
  }
  const nq = q.replace(/\s+/g, "");
  const items = rows.map(r => ({
    report_no: r.PRDLST_REPORT_NO, name: r.PRDLST_NM || "", company: r.BSSH_NM || "",
    intake: r.NTK_MTHD || "", function: (r.PRIMARY_FNCLTY || "").slice(0, 120),
    nutrients: parseLabel(r.STDR_STND),
  }));
  items.sort((a, b) => (!a.name.replace(/\s+/g, "").startsWith(nq)) - (!b.name.replace(/\s+/g, "").startsWith(nq)) ||
    (!Object.keys(a.nutrients).length) - (!Object.keys(b.nutrients).length) || a.name.length - b.name.length);
  const resp = json({ items: items.slice(0, 30), limited: key === "sample" });
  // 빈 응답(일시 오류)·체험키(5건 제한) 응답은 캐시 안 함
  if (items.length && key !== "sample") ctx.waitUntil(cache.put(cacheKey, resp.clone()));
  return resp;
}
