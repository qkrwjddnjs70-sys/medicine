// 성분노트 /api/identify — 사진에서 약을 읽어 JSON으로 돌려준다. Cloudflare Workers AI(비전 모델)만 쓴다(외부 유료 API 없음).
//   mode 없음  : 약 상자·병·약봉투 사진 → 제품명(items). 성분노트 약 목록과 맞추는 일은 화면(Engine.search)이 한다.
//   mode=pill : 꺼낸 알약 사진 → 각인·모양·색·제형(pills). 낱알식별 DB(data/pills.json)와 맞추는 일은 화면(pillSearch)이 한다.
// src/worker.js가 POST /api/identify를 여기로 보낸다. wrangler.toml의 [ai] binding = "AI" 필요.

// 앞에서부터 시도하고, 실패하거나 JSON을 못 만들면 다음 모델로
const MODELS = [
  "@cf/meta/llama-4-scout-17b-16e-instruct",
  "@cf/mistralai/mistral-small-3.1-24b-instruct",
  "@cf/google/gemma-3-12b-it",
];
const MEDIA = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_B64 = 5 * 1024 * 1024 * 4 / 3; // 약 5MB

// 값은 식약처 낱알식별 정보(web/data/pills.json)의 모양·색 이름과 같은 말(화면 칩과 그대로 맞춤)
const PILL_SHAPES = ["원형", "타원형", "장방형", "반원형", "삼각형", "사각형", "마름모형", "오각형", "육각형", "팔각형", "기타"];
const PILL_COLORS = ["하양", "노랑", "주황", "분홍", "빨강", "갈색", "연두", "초록", "청록", "파랑", "남색", "자주", "보라", "회색", "검정", "투명"];

const BOX_PROMPT = `You read a photo of Korean over-the-counter medicine or health supplement packaging (box, bottle, blister pack or pharmacy bag).
Report the product names printed on the package exactly as printed (usually Korean; keep the original spelling, drop slogans), the most prominent first, at most 3.
For each also copy the manufacturer, dosage form (정, 캡슐, 연질캡슐, 시럽, 내복액, 과립 …) and strength when visible, else empty string.
Only report text you can actually read. If none is legible, return an empty list and give the reason in "note" as one short Korean sentence.
Answer with JSON only, no other text:
{"items":[{"name":"","company":"","form":"","strength":""}],"note":""}`;

const PILL_PROMPT = `You look at a photo of loose tablets or capsules (out of the package) to help search the Korean drug identification database.
For each distinct pill (at most 3, most prominent first) report:
- print_front, print_back: letters/numbers imprinted or printed on each visible side, exactly as seen (uppercase Latin letters and digits). Empty string when a side is not visible or blank. Never guess characters you cannot see.
- shape: one of ${PILL_SHAPES.join(", ")} or empty string.
- color: one of ${PILL_COLORS.join(", ")} or empty string.
- form: "정제" for tablets, "캡슐" for capsules, or empty string.
Never name the drug. If no pill is visible, return an empty list and give the reason in "note" as one short Korean sentence.
Answer with JSON only, no other text:
{"pills":[{"print_front":"","print_back":"","shape":"","color":"","form":""}],"note":""}`;

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });

function parseJson(s) {
  if (s && typeof s === "object") return s;
  const m = String(s || "").match(/\{[\s\S]*\}/);
  if (!m) return null;
  try { return JSON.parse(m[0]); } catch { return null; }
}

const str = v => (typeof v === "string" ? v.trim() : "");
const oneOf = (v, a) => (a.includes(str(v)) ? str(v) : "");
const imprint = v => str(v).toUpperCase().replace(/[^0-9A-Z가-힣\s\-/]/g, "").slice(0, 20);

export async function handleIdentify(request, env) {
  if (!env.AI) return json({ ready: false });
  let body;
  try { body = await request.json(); } catch { return json({ ready: true, error: "사진을 읽지 못했어요" }, 400); }
  const { image, media_type, mode } = body || {};
  const pill = mode === "pill";
  if (typeof image !== "string" || !image || !MEDIA.has(media_type)) return json({ ready: true, error: "jpg, png, webp 사진만 올릴 수 있어요" }, 400);
  if (image.length > MAX_B64) return json({ ready: true, error: "사진이 너무 커요. 조금 작게 찍어 주세요" }, 413);

  const messages = [{
    role: "user",
    content: [
      { type: "text", text: pill ? PILL_PROMPT : BOX_PROMPT },
      { type: "image_url", image_url: { url: `data:${media_type};base64,${image}` } },
    ],
  }];
  let out = null, used = "";
  for (const model of MODELS) {
    try {
      const r = await env.AI.run(model, { messages, max_tokens: 600, temperature: 0.1 });
      out = parseJson(r && (r.response ?? r));
      if (out && Array.isArray(pill ? out.pills : out.items)) { used = model; break; }
      out = null;
    } catch (e) { /* 다음 모델로 */ }
  }
  if (!out) return json({ ready: true, error: "사진을 읽지 못했어요. 잠시 후 다시 시도해 주세요" }, 502);

  if (pill) {
    const pills = out.pills.map(p => ({
      print_front: imprint(p && p.print_front), print_back: imprint(p && p.print_back),
      shape: oneOf(p && p.shape, PILL_SHAPES), color: oneOf(p && p.color, PILL_COLORS), form: oneOf(p && p.form, ["정제", "캡슐"]),
    })).filter(p => p.print_front || p.print_back || p.shape || p.color).slice(0, 3);
    return json({ ready: true, pills, note: str(out.note), model: used });
  }
  const items = out.items.map(i => ({ name: str(i && i.name), company: str(i && i.company), form: str(i && i.form), strength: str(i && i.strength) }))
    .filter(i => i.name).slice(0, 3);
  return json({ ready: true, items, note: str(out.note), model: used });
}
