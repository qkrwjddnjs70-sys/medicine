import { handleSupp } from "./supp.js";
import { handleReviews } from "./reviews.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/api/supp") return handleSupp(request, env, ctx);
    if (request.method === "GET" && url.pathname === "/api/reviews") return handleReviews(request, env, ctx);
    return env.ASSETS.fetch(request);
  },
};
