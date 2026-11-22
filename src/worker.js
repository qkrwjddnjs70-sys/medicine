// Cloudflare Worker 진입점: /api/supp 만 처리하고, 나머지는 web/ 정적 파일(ASSETS)로 넘긴다.
import { handleSupp } from "./supp.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/api/supp" && request.method === "GET") return handleSupp(request, env, ctx);
    return env.ASSETS.fetch(request);
  },
};
