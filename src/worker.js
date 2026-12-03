import { handleSupp } from "./supp.js";
import { handleReviews } from "./reviews.js";
import { handlePrice } from "./price.js";
import { handleShop } from "./shop.js";
import { handleIdentify } from "./identify.js";
import { handleRx } from "./rx.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/api/supp") return handleSupp(request, env, ctx);
    if (request.method === "GET" && url.pathname === "/api/reviews") return handleReviews(request, env, ctx);
    if (request.method === "GET" && url.pathname === "/go/price") return handlePrice(request, env, ctx);
    if (request.method === "GET" && url.pathname === "/go/shop") return handleShop(request, env, ctx);
    if (request.method === "POST" && url.pathname === "/api/identify") return handleIdentify(request, env);
    if (request.method === "GET" && url.pathname.startsWith("/rx/")) return handleRx(request, env, ctx);
    return env.ASSETS.fetch(request);
  },
};
