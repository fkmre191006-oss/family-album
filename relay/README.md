# relay: a fixed address for the phone

`worker.js` is a Cloudflare Worker that gives the album app a fixed `https://album.<subdomain>.workers.dev` address.
The home computer opens a quick tunnel on each start and registers it here (`py run.py relay <address>` once,
then `start.bat`). Requests are streamed through; nothing is stored but the current link and the relay key.

Deploy (needs a D1 database bound as `DB`):

    npx wrangler d1 create family-album-relay
    npx wrangler deploy relay/worker.js --name album --compatibility-date 2025-01-01   # with the D1 binding in wrangler.toml
