# Nova London autopilot: setup (one time, about 30 minutes)

Everything here is free: public GitHub repos get unlimited Actions minutes,
Cloudflare Workers is free up to 100,000 taps a day, and Meta's API costs nothing.

## 1. Meta app (new app, separate from Dana's)

Dana's app already sends its button taps to Dana's worker, and one app can only
send them to one place, so Nova London gets its own app.

1. developers.facebook.com > My Apps > Create App > pick Instagram, type Business.
   Name it "Nova London Autopilot".
2. Add the Instagram product > API setup with Instagram business login.
3. Add the account @novabeautyclinic.london.
4. Permissions on: instagram_business_basic, instagram_business_manage_comments,
   instagram_business_manage_messages.
5. Generate the access token. Copy it. Do not paste it into chat.
6. App settings > Basic > copy the App secret.

## 2. GitHub secret

github.com/ardalanboxorgmehr-eng/nova-london-autopilot > Settings > Secrets and
variables > Actions > New repository secret:

| Name | Value |
|---|---|
| IG_ACCESS_TOKEN | the token from step 1.5 |

## 3. The button service (Cloudflare), on the Mac in Terminal

    cd ~/Desktop/nova-london-autopilot/worker
    npx wrangler login
    npx wrangler deploy                      (prints https://nova-gate.<name>.workers.dev)
    npx wrangler secret put IG_ACCESS_TOKEN  (same token)
    npx wrangler secret put APP_SECRET       (from step 1.6)
    npx wrangler secret put VERIFY_TOKEN     (any word you choose)

## 4. Connect the taps

Meta app > Instagram > Webhooks: callback URL = the Worker URL from step 3,
verify token = the same word. Subscribe to messaging_postbacks.

## 5. Test, then go live

Actions > comment-to-DM > Run workflow > mode dry_run. The log lists who it
would DM. When it looks right, Claude sets config.json dm.mode to "live".

## Every new post

Add one entry to rules.json: id, code (the part after /reel/ in the link),
word, keywords, dm (max 640 characters) and up to 3 link buttons.

## Token renewal

Instagram tokens last 60 days. Renew in the Meta app, then update the GitHub
secret and run `npx wrangler secret put IG_ACCESS_TOKEN` again.
