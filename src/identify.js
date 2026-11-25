// 성분노트 /api/identify — 약 상자·병·약봉투 사진에서 제품명을 읽어 JSON으로 돌려준다.
// 사진 속 이름을 성분노트 약 목록과 맞추는 일은 화면(web/index.html)이 Engine.search로 한다.
//
// src/worker.js가 POST /api/identify를 여기로 보낸다.
// 비밀값 등록(없으면 화면에 '준비 중' 안내만 나온다):
//   npx wrangler secret put ANTHROPIC_API_KEY

const MODEL = "claude-opus-5-5";
const MEDIA = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_B64 = 5 * 1024 * 1024 * 4 / 3; // API 이미지 한 장 한도 5MB (base64로는 약 6.7MB)

const SYSTEM = `You read photos of Korean over-the-counter medicines and health supplements: boxes, bottles, blister packs and pharmacy bags.
Report the product names printed on the package, exactly as printed (usually Korean, keep the original spelling, drop marketing slogans).
List the most prominent product first, at most 3 products. For each one also report the manufacturer, the dosage form (정, 캡슐, 연질캡슐, 시럽, 내복액, 과립 and so on) and the strength, copying what is printed and leaving a field empty when it is not visible.
Only report text you can actually read. If no medicine or supplement package is visible, or the name is not legible, return an empty list and say why in note, in one short Korean sentence.`;

const SCHEMA = {
  type: "object",
  properties: {
    items: {
      type: "array",
      items: {
        type: "object",
        properties: {
          name: { type: "string", description: "제품명, 포장에 적힌 그대로" },
          company: { type: "string", description: "제조사, 안 보이면 빈 문자열" },
          form: { type: "string", description: "제형, 안 보이면 빈 문자열" },
          strength: { type: "string", description: "함량, 안 보이면 빈 문자열" },
        },
        required: ["name", "company", "form", "strength"],
        additionalProperties: false,
      },
    },
    note: { type: "string", description: "읽지 못했을 때 이유, 한국어 한 문장. 읽었으면 빈 문자열" },
  },
  required: ["items", "note"],
  additionalProperties: false,
};

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });

export async function handleIdentify(request, env) {
  if (!env.ANTHROPIC_API_KEY) return json({ ready: false });
  let body;
  try { body = await request.json(); } catch { return json({ ready: true, error: "사진을 읽지 못했어요" }, 400); }
  const { image, media_type } = body || {};
  if (typeof image !== "string" || !image || !MEDIA.has(media_type)) return json({ ready: true, error: "jpg, png, webp 사진만 올릴 수 있어요" }, 400);
  if (image.length > MAX_B64) return json({ ready: true, error: "사진이 너무 커요. 조금 작게 찍어 주세요" }, 413);

  const res = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-api-key": env.ANTHROPIC_API_KEY,
      "anthropic-version": "2026-10-21",
      "anthropic-beta": "server-side-fallback-2026-07-01",
    },
    body: JSON.stringify({
      model: MODEL,
      max_tokens: 16000,
      fallbacks: "default",
      output_config: { effort: "low", format: { type: "json_schema", schema: SCHEMA } },
      system: SYSTEM,
      messages: [{
        role: "user",
        content: [
          { type: "image", source: { type: "base64", media_type, data: image } },
          { type: "text", text: "이 사진 속 약의 제품명을 읽어 주세요." },
        ],
      }],
    }),
  });
  if (!res.ok) {
    const retry = res.status === 429 || res.status >= 500;
    return json({ ready: true, error: retry ? "지금 사람이 많아요. 잠시 후 다시 시도해 주세요" : "사진을 읽지 못했어요" }, 502);
  }
  const msg = await res.json();
  if (msg.stop_reason === "refusal") return json({ ready: true, error: "이 사진은 읽을 수 없어요. 다른 사진으로 시도해 주세요" });
  if (msg.stop_reason === "max_tokens") return json({ ready: true, error: "사진을 읽지 못했어요. 다시 시도해 주세요" });
  const text = (msg.content || []).find(b => b.type === "text")?.text;
  let out;
  try { out = JSON.parse(text); } catch { return json({ ready: true, error: "사진을 읽지 못했어요. 다시 시도해 주세요" }); }
  const items = (out.items || []).filter(i => i && i.name && i.name.trim()).slice(0, 3);
  return json({ ready: true, items, note: out.note || "" });
}
