// Nova London follow gate, 8 Dec 2026 (copied from Dana's, with link buttons).
// Instagram calls this the moment someone taps «دریافت فایل» or «فالو کردم».
// Not following: ask them to follow, with a «فالو کردم» button.
// Following (or Instagram will not say): send the post's plan with its link buttons.
// Secrets (wrangler secret put): IG_ACCESS_TOKEN, APP_SECRET, VERIFY_TOKEN.

const API = "https://graph.instagram.com/v25.0";
const RAW = "https://raw.githubusercontent.com/ardalanboxorgmehr-eng/nova-london-autopilot/main";

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === "GET") {
      const ok = url.searchParams.get("hub.mode") === "subscribe" &&
        url.searchParams.get("hub.verify_token") === env.VERIFY_TOKEN;
      return new Response(ok ? url.searchParams.get("hub.challenge") : "forbidden", { status: ok ? 200 : 403 });
    }
    if (req.method !== "POST") return new Response("ok");
    const body = await req.text();
    if (!(await signed(body, req.headers.get("x-hub-signature-256") || "", env.APP_SECRET))) {
      return new Response("bad signature", { status: 401 });
    }
    ctx.waitUntil(handle(JSON.parse(body), env).catch((e) => console.log("error", e.message)));
    return new Response("EVENT_RECEIVED");
  },
};

async function handle(data, env) {
  for (const entry of data.entry || []) {
    for (const ev of entry.messaging || []) {
      if (ev.message && ev.message.is_echo) continue;
      const payload = (ev.postback && ev.postback.payload) ||
        (ev.message && ev.message.quick_reply && ev.message.quick_reply.payload) || "";
      const m = /^NOVA:(SEND|FOLLOWED):(.+)$/.exec(payload);
      if (!m || !ev.sender) continue;
      await tap(env, ev.sender.id, m[1], m[2]);
    }
  }
}

async function tap(env, user, kind, rid) {
  const rules = await (await fetch(`${RAW}/rules.json`, { cf: { cacheTtl: 120 } })).json();
  const post = (rules.posts || []).find((p) => p.id === rid);
  if (!post) return console.log("no rule for", rid);
  const follows = await isFollower(env, user);
  if (follows === false) {
    const text = kind === "SEND" ? rules.gate : rules.gate_again;
    return send(env, user, template(text, [{ type: "postback", title: rules.gate_button, payload: `NOVA:FOLLOWED:${rid}` }]));
  }
  // true, or unknown: never leave someone without the plan.
  const buttons = (post.buttons || []).slice(0, 3).map((b) => ({ type: "web_url", title: b.title, url: b.url }));
  return send(env, user, buttons.length ? template(post.dm.slice(0, 640), buttons) : { text: post.dm });
}

async function isFollower(env, user) {
  try {
    const r = await fetch(`${API}/${user}?fields=is_user_follow_business&access_token=${env.IG_ACCESS_TOKEN}`);
    const j = await r.json();
    return typeof j.is_user_follow_business === "boolean" ? j.is_user_follow_business : null;
  } catch {
    return null;
  }
}

function template(text, buttons) {
  return { attachment: { type: "template", payload: { template_type: "button", text, buttons } } };
}

async function send(env, user, message) {
  const r = await fetch(`${API}/me/messages?access_token=${env.IG_ACCESS_TOKEN}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ recipient: { id: user }, message }),
  });
  if (!r.ok) console.log("send failed", r.status, (await r.text()).slice(0, 300));
}

async function signed(body, header, secret) {
  if (!secret || !header.startsWith("sha256=")) return false;
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(body));
  const hex = [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return hex === header.slice(7);
}
