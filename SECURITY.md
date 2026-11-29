# Security and Responsible Use

## Reporting a vulnerability

Please do not open a public issue for security problems. Use the **Report a vulnerability** button under this repository's **Security** tab, or email iamqasimrazamalik@gmail.com with the subject `voice-cloner security`. You should get a reply within 7 days.

Include the version or commit, how to reproduce it, and what an attacker could do with it.

## Security model

### Threat model

The studio at https://voice-cloner-ten.vercel.app is a public web page. The backend that does the work runs on **your own PC, laptop or Colab**, and the page in your browser talks to it at `http://127.0.0.1:8000` (or through a tunnel). Things we defend against:

- **Other web pages and sites** you visit trying to use your local backend (cross-site requests, DNS rebinding, `<audio>`/`<img>` tricks).
- **The hosted studio itself, or anything that compromises it or its dependencies.** It must not be able to drive every backend that happens to be running: a backend only obeys a browser that holds *your* key.
- **Other devices on your network** and, with `up`, **anyone on the internet** who finds your tunnel address.
- **Key leaks** through browser history, server logs and `Referer` headers, and **guessing** the key.
- **Abuse of a working connection** (flooding the GPU queue) and **misuse of voice cloning** (cloning someone without permission, passing off synthetic speech as real).

### Pairing key

`python -m voice_cloner api` and `python -m voice_cloner up` always run with an API key (the "pairing key"):

- It is generated once (`secrets.token_urlsafe(32)`) and saved in `<home>/.api_key` (default `~/VoiceCloner/.api_key`) with permissions `0600` (only your user can read it; on Windows the file lives in your user profile). Later runs reuse it. `--new-key` makes a new one, which disconnects every studio and link that used the old one. `VOICE_CLONER_API_KEY` overrides the saved key.
- On start, `api` (and `up`) print the local address, the key (for typing into Settings by hand) and a one-click **connect link** (`https://voice-cloner-ten.vercel.app/#api=http%3A%2F%2F127.0.0.1%3A8000&pair=…`). The link carries a **one-time pairing code**, not the key: the studio exchanges it once for the key (`POST /api/pair`), stores the key in that browser and removes the code from the address bar. A code works once and only for 10 minutes, and lives only in the backend's memory, so a link left in your browser history, a screenshot or a process list is useless afterwards. Settings → "pair another device" asks the backend for a fresh code. `--open` (used by the launchers) opens the link for you.
- Every `/api/*` request must carry the key in the `X-API-Key` header, except `GET /api/health`, which reveals only `{ok, auth_required, version}`.
- **Key-less mode** is only for development: `--no-key` (allowed only with a loopback `--host`) or the CPU test stub. A key-less backend answers this computer only, and refuses every browser origin except `localhost` / `127.0.0.1` (the dev studio on port 3000). The hosted studio cannot use it.
- Binding to a non-loopback address (`--host 0.0.0.0`) is refused without a key.
- The `Host` header is checked with and without a key (DNS rebinding): only `localhost`, IP addresses and names in `VOICE_CLONER_ALLOWED_HOSTS` are accepted; `up` adds its tunnel's hostname automatically.
- Only registered speech models and your own trained adapters can be loaded through the API — never an arbitrary Hugging Face repository or a file path.
- The interactive API docs (`/docs`, `/openapi.json`) are turned off.

### Signed links (no key in URLs)

Browsers load audio (`<audio src>`), job progress (`EventSource`) and downloads by URL, where a header cannot be added. Instead of putting the key in those URLs, the studio asks `POST /api/sign` for short-lived links: `?sig=<HMAC-SHA256(key, "GET|path|query|exp")>&exp=<unix time>`, valid for one exact path and its query parameters (only `after`, which EventSource changes when it reconnects, is left out), for GET/HEAD only, for 1 hour by default (24 hours at most). An expired, altered or re-used-on-another-path link is refused. `?key=` in URLs still works for one release so older studios and scripts don't break, but it is **deprecated**: the backend logs a warning, and it will be removed.

### Brute-force and abuse guardrails

- **Lockout:** 10 wrong keys, forged link signatures or wrong pairing codes from one address within 5 minutes → for 5 minutes that address gets `429 Too Many Requests` for every further *wrong* attempt, so guessing stops. The right key (or a valid signed link or pairing code) **always works**, even during a lockout, so nobody can lock you out of your own backend. Failed attempts made by other websites through no-cors loads (for example `<img src="http://127.0.0.1:8000/api/status?key=wrong">`, recognisable by `Sec-Fetch-Site: cross-site` without an `Origin`) are not counted at all. With `up`, the API trusts `X-Forwarded-For` only from the local tunnel (`127.0.0.1`), so the lockout counts each internet client's real address; plain `api` ignores forwarding headers entirely.
- **Rate limit:** at most `VOICE_CLONER_RATE` write requests per minute per client (default 120).
- **Job cap:** at most `VOICE_CLONER_MAX_JOBS_PER_CLIENT` queued + running GPU jobs per client (default 3).
- **Upload cap:** `VOICE_CLONER_MAX_UPLOAD_MB` (default 300), enforced while streaming.
- **Response headers:** `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY` everywhere, `Cache-Control: no-store` on API JSON, and zip/srt/txt downloads are always sent as attachments.
- **Logs:** keys, link signatures and pairing codes are never logged; the access log shows `key=***` / `sig=***` (also when the parameter name is percent-encoded).
- All key and signature comparisons are constant-time.

### What is and isn't protected

- **Anyone who has your key has full access** to your backend: your voices, history and GPU. Don't share it, don't paste the connect link in chats or screenshots, and rotate it with `--new-key` if it leaks.
- The key protects the connection, not the files on your disk: other programs running as your user can read `~/VoiceCloner` (including `.api_key`).
- Traffic to `127.0.0.1` never leaves your computer. Over a network or tunnel, use HTTPS (`up` uses a Cloudflare HTTPS tunnel); don't expose plain HTTP on the internet.
- The hosted studio is static: your audio goes from your browser straight to your own backend, not to the studio's server.

### Colab and `up` tunnels

`python -m voice_cloner up` puts your backend on a public HTTPS address (Cloudflare quick tunnel) so the hosted studio can reach a Colab or remote GPU. It always uses the pairing key (`--new-key` to rotate), prints a one-time connect link, accepts only its own tunnel hostname in the `Host` header, and the tunnel address changes every run. Anyone who learns both the address and the key can use the backend until you stop it: stop the cell or press Ctrl+C when you're done. MCP over HTTP (`python -m voice_cloner mcp --transport http`) also requires a token: `VOICE_CLONER_MCP_TOKEN`, or on loopback the same pairing key.

### Responsible-use guardrails

- **Consent:** creating or importing a voice (`POST /api/voices`, `/api/voices/import`, `/api/captures/{id}/promote`, `/api/datasets/prepare`, adding a reference candidate, the MCP `clone_voice` tool, and the Gradio app's Save / Prepare dataset buttons) requires `consent: true`, meaning "I own this voice or have the speaker's permission". The confirmation and its time are stored with the voice (`meta.json`); voices made before this existed keep working and are listed as "no consent recorded".
- **AI disclosure:** every WAV and MP3 the backend writes is marked as AI-generated in its metadata (WAV `LIST/INFO` `ICMT` = "AI-generated with Voice Cloner (voice: …)" and `ISFT` = "Voice Cloner <version>"; MP3 ID3 `COMM` + `TSSE`). The audio itself is unchanged. History entries record `"ai_generated": true`. Metadata can be stripped by other tools, so still label synthetic audio where you publish it.
- **Blocked phrases:** organisations can set `VOICE_CLONER_BLOCKED_PHRASES` to a text file (one phrase per line). Generation requests whose text contains a listed phrase are refused — in the API and the Gradio app. Matching ignores case, invisible characters, punctuation, Arabic/Urdu letter variants and harakat, and also checks the text after your pronunciation rules and what speech-to-voice heard. Off by default. It is a speed bump, not a guarantee: determined users can still find spellings it misses.

### The Gradio app

`python -m voice_cloner app` on this computer needs no login. With `--share` (a public gradio.live link) or a non-loopback `--host`, it requires a login: user `voice`, password = your pairing key (printed at start; the same key `api` uses).
- **MCP:** the `audio_url` argument (download a clip from a link) is off unless `VOICE_CLONER_MCP_ALLOW_URLS=1`; when on, private, local and cloud-metadata addresses stay blocked.

### Settings

| Setting | Default | What it does |
|---|---|---|
| `VOICE_CLONER_API_KEY` | saved key in `<home>/.api_key` | the pairing key; overrides the saved one |
| `--no-key` (`api`) | off | key-less mode, loopback only; the hosted studio cannot connect |
| `--new-key` (`api`, `up`) | off | make a new pairing key |
| `VOICE_CLONER_MAX_JOBS_PER_CLIENT` | `3` | queued + running GPU jobs per client |
| `VOICE_CLONER_BLOCKED_PHRASES` | unset | path of a blocked-phrases file |
| `VOICE_CLONER_MCP_ALLOW_URLS` | off | `1` lets MCP tools download `audio_url` links |
| `VOICE_CLONER_CORS` | local dev studio + hosted studio | comma-separated browser origins allowed by CORS (replaces the defaults) |
| `VOICE_CLONER_UI` | `https://voice-cloner-ten.vercel.app` | the hosted studio address (used for CORS and the connect link; empty = none) |
| `VOICE_CLONER_RATE` | `120` | write requests per minute per client |
| `VOICE_CLONER_MAX_UPLOAD_MB` | `300` | largest upload |

## Secrets

The only secret Voice Cloner creates is your pairing key (`~/VoiceCloner/.api_key`). Never commit it, other tokens (for example a Hugging Face token), `.env` files, or private voice recordings to this repository or to a fork.

## Responsible use

Voice cloning can be misused. By using this project you agree to:

- clone only your own voice, or a voice whose owner has given you clear permission;
- never use a cloned voice to impersonate someone, commit fraud, harass, or mislead people about who is speaking;
- label synthetic audio as AI-generated where your platform or local law requires it;
- follow the license of the OmniVoice model and the laws of your country.

Report misuse of this project to the email above.
