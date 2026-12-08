# nova-london-autopilot

Comment-to-DM for Instagram @novabeautyclinic.london (Nova Farsi, charkh series).
Reads every post's comments every 15 minutes and answers the post's word with
a DM button, a follow check and the full plan with its Telegram and website
links. Comments the page already answered (Blotato or by hand) are skipped.

- rules.json: one entry per post
- scripts/dm_reply.py: the sweep (GitHub Actions, .github/workflows/dm.yml)
- worker/: the Cloudflare service that answers button taps
- SETUP.md: one-time setup
