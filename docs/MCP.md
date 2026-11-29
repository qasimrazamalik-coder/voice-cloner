# Voice Cloner for any LLM (MCP server + tool layer)

Let an AI assistant do the cloning workflow for you: check a reference clip, create a voice, generate speech, review weak
sentences, retake them, export in the right format, apply effects, transcribe audio and answer how-to questions from the project docs.

Two ways in, one tool list (`voice_cloner/toolspec.py` is the single source of truth):

| Way | For | Command |
|---|---|---|
| **MCP server** | Claude Desktop/Code, Codex, Cursor, VS Code, Windsurf, Cline, Gemini CLI, ChatGPT, Grok API, LM Studio, Open WebUI (via mcpo) | `python -m voice_cloner mcp` |
| **Function-calling manifest** | any model/framework that takes OpenAI-style `tools` | `GET /api/tools`, or `python -m voice_cloner agent "..."` for Ollama / OpenAI-compatible servers |

The MCP server is a thin client of the **running REST API**, so it shares your voices and the single GPU queue and never loads a model itself
(no torch, starts instantly, works on machines without a GPU).

## Honesty note: what was and was not tested

* **Tested here (automated, `tests/test_mcp.py`):** every tool against a fake Voice Cloner API; a real MCP client (the official Python SDK, `mcp` 2.3.0)
  talking to `python -m voice_cloner mcp` over **stdio** and **streamable HTTP** (with and without the bearer token); the Ollama-style and OpenAI-style agent loop against a fake LLM server.
* **Not tested:** none of the third-party clients below (Claude Desktop, Codex, Cursor, ChatGPT, ...) were actually run in the sandbox where this was written,
  and the real GPU engine was not exercised. Each client section says whether its *configuration format* was checked against the vendor's official docs on 2026-11-29. Client UIs change often: if something differs, trust the vendor docs.

## 1. Start the pieces

```bash
pip install -r requirements-api.txt "mcp>=2"   # the MCP SDK (tested with 2.3.0)
python -m voice_cloner api                      # terminal 1: the REST API on http://127.0.0.1:8000
python -m voice_cloner mcp                      # what clients launch for you (stdio); you rarely run this by hand
```

In every config below, replace `/ABS/PATH/TO/python` with the Python that has the project installed (`which python` / `where python`; absolute paths avoid "command not found" in GUI apps) and `/ABS/PATH/TO/voice-cloner` with the repo folder.
If your API runs elsewhere or uses a key, add `VOICE_CLONER_API` / `VOICE_CLONER_API_KEY` to the server's `env`.

Environment variables (all optional):

| Variable | Default | Meaning |
|---|---|---|
| `VOICE_CLONER_API` | `http://127.0.0.1:8000` | where the REST API runs |
| `VOICE_CLONER_API_KEY` | the saved pairing key | sent as `X-API-Key`; if unset, the key `python -m voice_cloner api` saved in `<home>/.api_key` is used. Never appears in tool results |
| `VOICE_CLONER_MCP_OUT` | `~/VoiceCloner/mcp-out` | where generated audio files are saved |
| `VOICE_CLONER_MCP_TIMEOUT` | `900` | seconds to wait for one job before cancelling it |
| `VOICE_CLONER_MCP_TOKEN` | the API pairing key | token for the HTTP transport (`Authorization: Bearer …` or `X-API-Key`). Always required over HTTP: on loopback it defaults to the API's pairing key (`VOICE_CLONER_API_KEY` or `<home>/.api_key`); off loopback it must be set explicitly |
| `VOICE_CLONER_MCP_ALLOW_URLS` | off | `1` turns the `audio_url` argument on (all SSRF checks still apply). Off by default: use `audio_path` / `audio_base64` |
| `VOICE_CLONER_MCP_ALLOW_LOCAL_URLS` | off | with `ALLOW_URLS=1`, `1` also lets `audio_url` point at localhost/private addresses |
| `VOICE_CLONER_MCP_MAX_UPLOAD_MB` / `_MAX_DOWNLOAD_MB` | 100 / 200 | size caps |
| `VOICE_CLONER_MCP_SESSION` | derived from user+host | the `X-Session` id; retakes work on the latest `speak` of this session |

## 2. Client setup

### Claude Desktop - Verified against https://modelcontextprotocol.io/docs/develop/connect-local-servers on 2026-11-29
Edit `claude_desktop_config.json` (Settings > Developer > Edit Config; macOS `~/Library/Application Support/Claude/`, Windows `%APPDATA%\Claude\`, Linux `~/.config/Claude/`), then fully quit and restart:
```json
{
  "mcpServers": {
    "voice-cloner": {
      "command": "/ABS/PATH/TO/python",
      "args": ["-m", "voice_cloner", "mcp"],
      "env": { "VOICE_CLONER_API": "http://127.0.0.1:8000" }
    }
  }
}
```
(Windows paths in JSON need doubled backslashes.) The page above documents local stdio servers via this file only; remote servers in Claude Desktop are added through its connectors UI, which was not checked.

### Claude Code - Verified against https://code.claude.com/docs/en/mcp on 2026-11-29
```bash
claude mcp add --env VOICE_CLONER_API=http://127.0.0.1:8000 --transport stdio voice-cloner -- /ABS/PATH/TO/python -m voice_cloner mcp
claude mcp list
```
Remote/HTTP form (see section 3): `claude mcp add --transport http voice-cloner http://127.0.0.1:8765/mcp --header "Authorization: Bearer $VOICE_CLONER_MCP_TOKEN"`.
Shareable `.mcp.json` entry: `{"mcpServers":{"voice-cloner":{"command":"python","args":["-m","voice_cloner","mcp"]}}}`.

### OpenAI Codex CLI - Verified against https://learn.chatgpt.com/docs/extend/mcp?surface=cli on 2026-11-29
`~/.codex/config.toml`:
```toml
[mcp_servers.voice-cloner]
command = "/ABS/PATH/TO/python"
args = ["-m", "voice_cloner", "mcp"]
tool_timeout_sec = 900          # default is 60 s: speech generation can take longer

[mcp_servers.voice-cloner.env]
VOICE_CLONER_API = "http://127.0.0.1:8000"
```
HTTP: `url = "http://127.0.0.1:8765/mcp"` and `bearer_token_env_var = "VOICE_CLONER_MCP_TOKEN"`. The page documents `codex mcp add` only for OAuth servers, so edit the file for stdio.

### Cursor - Verified against https://cursor.com/docs/context/mcp on 2026-11-29
`~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project):
```json
{
  "mcpServers": {
    "voice-cloner": {
      "command": "/ABS/PATH/TO/python",
      "args": ["-m", "voice_cloner", "mcp"],
      "env": { "VOICE_CLONER_API": "http://127.0.0.1:8000" }
    }
  }
}
```
Remote: `{"url": "http://127.0.0.1:8765/mcp", "headers": {"Authorization": "Bearer ${env:VOICE_CLONER_MCP_TOKEN}"}}`.

### VS Code (GitHub Copilot) - Verified against https://code.visualstudio.com/docs/agents/reference/mcp-configuration on 2026-11-29
`.vscode/mcp.json` (note: top-level key is `servers`, not `mcpServers`):
```json
{
  "servers": {
    "voice-cloner": {
      "type": "stdio",
      "command": "/ABS/PATH/TO/python",
      "args": ["-m", "voice_cloner", "mcp"],
      "env": { "VOICE_CLONER_API": "http://127.0.0.1:8000" }
    }
  }
}
```
One-liner: `code --add-mcp '{"name":"voice-cloner","type":"stdio","command":"/ABS/PATH/TO/python","args":["-m","voice_cloner","mcp"]}'`.
That page labels this "editor-managed mcp.json" format as belonging to a deprecated local harness and points newer Copilot setups at `mcpServers` in `~/.copilot/mcp-config.json` or a workspace `.mcp.json`; which applies to your VS Code version was not checked.

### Windsurf - Not verified for Windsurf itself - format may differ
Windsurf's MCP docs URL redirected to the "Devin Local" docs (https://docs.devin.ai/cli/extensibility/mcp/configuration.md), which document `mcpServers` with `command`/`args`/`env` in `~/.config/devin/mcp_config.json` or `.devin/mcp_config.json`. The page does not describe Windsurf's own file, so the Windsurf location (historically under `~/.codeium/windsurf/`) was **not** confirmed. The entry shape is the same as Cursor's; open Windsurf's MCP settings panel and paste:
```json
{ "mcpServers": { "voice-cloner": { "command": "/ABS/PATH/TO/python", "args": ["-m", "voice_cloner", "mcp"] } } }
```

### Cline - Verified against https://docs.cline.bot/mcp/configuring-mcp-servers on 2026-11-29
In the Cline panel: MCP Servers > Configure > Configure MCP Servers (CLI: `~/.cline/data/settings/cline_mcp_settings.json`):
```json
{
  "mcpServers": {
    "voice-cloner": {
      "command": "/ABS/PATH/TO/python",
      "args": ["-m", "voice_cloner", "mcp"],
      "env": { "VOICE_CLONER_API": "http://127.0.0.1:8000" },
      "disabled": false,
      "autoApprove": ["status", "list_voices", "voice_info", "list_history", "list_effect_presets", "search_docs", "ask_docs"]
    }
  }
}
```
Remote: `"type": "streamableHttp"`, `"url"`, `"headers"` (omitting `type` selects legacy SSE, which this server does not offer). Only auto-approve the read-only tools.

### Gemini CLI - Verified against https://geminicli.com/docs/tools/mcp-server/ on 2026-11-29
`~/.gemini/settings.json` (user) or `.gemini/settings.json` (project):
```json
{
  "mcpServers": {
    "voice-cloner": {
      "command": "/ABS/PATH/TO/python",
      "args": ["-m", "voice_cloner", "mcp"],
      "env": { "VOICE_CLONER_API": "http://127.0.0.1:8000" },
      "timeout": 900000
    }
  }
}
```
CLI: `gemini mcp add -s user -e VOICE_CLONER_API=http://127.0.0.1:8000 voice-cloner /ABS/PATH/TO/python -m voice_cloner mcp`. Streamable HTTP uses `"httpUrl"` (not `url`, which is SSE).

### ChatGPT - Verified against https://developers.openai.com/api/docs/guides/custom-mcp-server on 2026-11-29 (important limits below)
ChatGPT (web) adds custom MCP servers at chatgpt.com/plugins > plus > "Add custom MCP server" > name > Connection: Server URL (or a "Secure MCP Tunnel") > authentication > confirm > "Create as a plugin". The page says the server must speak SSE or streamable HTTP and lists authentication as **No authentication** or **OAuth**; it does **not** mention static bearer tokens or API keys. Consequences:
* ChatGPT runs in OpenAI's cloud, so `127.0.0.1` is unreachable. You need a public HTTPS URL (a tunnel such as `cloudflared tunnel --url http://127.0.0.1:8765`, ngrok, Tailscale Funnel) **or** ChatGPT's Secure MCP Tunnel option. The page did not say whether a plain public HTTPS URL is mandatory; check it.
* This server's own auth is a bearer token. ChatGPT's documented options do not include sending one, so a token-protected server cannot be connected to ChatGPT as documented. Do **not** "fix" this by exposing the server with no token: anyone with the URL could use your voices and make the server read audio files you name. Put an authenticating tunnel/proxy (OAuth or access policy) in front, or skip ChatGPT.
* When tunnelling to a loopback server add `--allowed-host your-tunnel-domain` so Host-header checks pass.
* Keeping the token (and any tunnel credentials) secret is your responsibility: anyone holding them can drive your voice cloner.
* Write tools are confirmed by default in ChatGPT; read-only detection uses the `readOnlyHint` annotations this server sets.

### Grok / xAI API - Verified against https://docs.x.ai/docs/guides/tools/remote-mcp-tools on 2026-11-29
xAI's Responses API calls remote MCP servers from xAI's cloud (so it needs a public HTTPS URL, see the tunnel notes above; "Only Streaming HTTP and SSE transports are supported", no stdio):
```bash
curl https://api.x.ai/v1/responses -H "Authorization: Bearer $XAI_API_KEY" -H "Content-Type: application/json" -d '{
  "model": "<a grok model>",
  "input": "List my Voice Cloner voices",
  "tools": [{"type": "mcp", "server_url": "https://YOUR-TUNNEL/mcp", "server_label": "voicecloner",
             "authorization": "<VOICE_CLONER_MCP_TOKEN>", "allowed_tools": ["list_voices", "status"]}]
}'
```
The page defines `authorization` ("a token sent in the Authorization header") but gives no example with it; whether it adds the `Bearer ` prefix was not documented, so if you get 401, try `"authorization": "Bearer <token>"` or `"headers"`. The Grok chat apps were not checked.

### LM Studio - Verified against https://lmstudio.ai/docs/app/mcp on 2026-11-29
Program tab > Install > Edit mcp.json (same notation as Cursor; docs show a remote example; local stdio is supported since 0.3.17 but the page shows no stdio JSON, so the entry below applies Cursor's notation):
```json
{ "mcpServers": { "voice-cloner": { "command": "/ABS/PATH/TO/python", "args": ["-m", "voice_cloner", "mcp"] } } }
```
Use a model with tool-calling support. Small local models may pick tools poorly: `python -m voice_cloner agent --openai-url http://127.0.0.1:1234/v1 --model <name> "..."` is a simpler fallback.

### Open WebUI (via mcpo) - mcpo verified against https://github.com/open-webui/mcpo on 2026-11-29; Open WebUI's own page was not reachable: Not verified — format may differ
mcpo wraps an MCP server as an OpenAPI tool server:
```bash
uvx mcpo --port 8001 --api-key "CHOOSE-A-SECRET" -- /ABS/PATH/TO/python -m voice_cloner mcp
# docs at http://127.0.0.1:8001/docs ; or against the HTTP transport:
mcpo --port 8001 --api-key "CHOOSE-A-SECRET" --server-type streamable-http -- http://127.0.0.1:8765/mcp
```
Then add `http://127.0.0.1:8001` as a tool server in Open WebUI's settings (the exact menu names and how it passes the API key were not checked).

### Ollama - Not verified — format may differ (Ollama's docs page was not reachable; the agent follows the /api/chat tool-calling shape from memory and is tested only against a fake server)
Ollama has no MCP client. Two options:
```bash
ollama pull qwen2.5:7b                                 # any model with tool-calling support
python -m voice_cloner agent --model qwen2.5:7b "check /home/me/ref.wav, clone it as Sam, then say hello in English as mp3"
python -m voice_cloner agent --openai-url http://127.0.0.1:11434/v1 --model qwen2.5:7b "list my voices"   # OpenAI-compatible mode (llama.cpp, vLLM, LM Studio too)
```
Or fetch the manifest yourself: `curl http://127.0.0.1:8000/api/tools` returns `{"tools": [{name, description, parameters}, ...]}`; wrap each as `{"type":"function","function": <entry>}` and run your own loop with `voice_cloner.toolspec.call_tool(name, args, ApiClient())`. The agent prints every tool call and a result summary and stops after `--max-steps` (default 12).

### Meta / Muse-style and other clients - Not verified — format may differ
No official Meta documentation was read. Any client that can launch a stdio MCP server needs only: command `/ABS/PATH/TO/python`, arguments `-m voice_cloner mcp`. Any client that connects to remote MCP servers needs a streamable-HTTP URL (`http://127.0.0.1:8765/mcp`, or your HTTPS tunnel) and a way to send `Authorization: Bearer <token>`. Clients without MCP can use `GET /api/tools`.

## 3. HTTP transport

```bash
export VOICE_CLONER_MCP_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
python -m voice_cloner mcp --transport http --port 8765                 # http://127.0.0.1:8765/mcp
python -m voice_cloner mcp --transport http --host 0.0.0.0 --port 8765  # LAN: token is REQUIRED, otherwise it refuses to start
```
Every request needs `Authorization: Bearer <token>` (401 otherwise). Without a token the server only starts on loopback and logs a warning.

## 4. Security notes

* **Loopback by default, always a token.** HTTP binds `127.0.0.1` and every request needs the token (on loopback, the API pairing key unless `VOICE_CLONER_MCP_TOKEN` is set); any other host refuses to start without `VOICE_CLONER_MCP_TOKEN`. Protect that token like a password; the token is never logged or returned. Do not expose the port on the internet without TLS (a tunnel provides it).
* **What the tools can read:** only local audio files whose path the LLM passes (`audio_path`): must be an existing regular file (not a directory/device/pipe) with an audio extension (wav, mp3, flac, ogg, opus, m4a, aac, webm, mp4, wma, aiff), also checked on the target of a symlink, max 100 MB. File contents go **only** to the Voice Cloner API you configured. Note that a model can still ask to upload *any* audio file you own, so keep the client's tool-approval prompts on for `clone_voice` and `transcribe`.
* **What they write:** audio files into `VOICE_CLONER_MCP_OUT` (names sanitised) and, through the API, voices/history. Nothing is deleted by any tool. `clone_voice` with an existing name **overwrites** that voice (flagged `destructiveHint`; it reports `replaced_existing`).
* **`audio_url`:** off unless `VOICE_CLONER_MCP_ALLOW_URLS=1`; then only http/https; link-local and metadata addresses (169.254.0.0/16, fe80::/10, `metadata.google.internal`) are always blocked; loopback and private ranges are blocked unless `VOICE_CLONER_MCP_ALLOW_LOCAL_URLS=1`. Every connection (including redirects) is checked against the address it actually connects to; size capped.
* **Prompt injection:** transcripts, "heard" text, voice names and doc passages originate from audio or files; the server's instructions tell the model to treat them as data. Still review what an agent does.
* The API's own key and rate limit continue to apply; the MCP server adds no way around them.

## 5. Tool reference

| Tool | Does | Read-only |
|---|---|---|
| `status` | API up? GPU, busy, languages, voices | yes |
| `list_voices` / `voice_info` | saved voices; a voice's reference transcript and quality report | yes |
| `check_reference` | analyse a clip before cloning; plain-English grade and advice | yes (uploads for analysis) |
| `clone_voice` | create/overwrite a voice from a clip (waits for the job) | no |
| `speak` | text to audio file (draft/final/max, speed, wav/mp3/flac/ogg/opus/m4a, optional effects preset) with weak-sentence report | no |
| `retake_part` | redo one weak sentence of the latest `speak` | no |
| `export_audio` | convert a take: format, sample rate, normalise, preset | no |
| `apply_effects` / `list_effect_presets` | effect presets (new take, original kept); list presets/formats | no / yes |
| `list_history` / `list_captures` | recent takes; saved captures | yes |
| `transcribe` | Urdu/English speech to text with timestamps | no |
| `search_docs` / `ask_docs` | search the docs / get a grounded answer | yes |
| `batch_speak` | many scripts, one voice, one zip | no |

Resources: `voicecloner://guide/{name}` serves the markdown guides in `voice_cloner/knowledge/` (discovered at runtime; none are listed if the folder is empty). Prompts: `clone_my_voice`, `narrate_script`, `fix_weak_sentences`.

## 6. Example conversations

> **You:** Clone my voice from ~/Desktop/me.wav, call it Sam.
> *Assistant:* calls `check_reference` ("ok: 8.2 s, some background noise") then `list_voices` (no `Sam`), then `clone_voice` and a `speak` draft test; replies with the saved path.

> **You:** Read this paragraph in English as an mp3 for my podcast.
> *Assistant:* `speak` (draft) shows sentence 4 red, heard "trick sentence"; `retake_part` 4 with a respelling; `speak` (final, mp3); reports `~/VoiceCloner/mcp-out/<stamp>.mp3`.

> **You:** Make that sound like a radio announcer.
> *Assistant:* `list_effect_presets`, `apply_effects` with `Radio` on the last stamp; `export_audio` as m4a.

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| "Voice Cloner API is not running at ..." | start it: `python -m voice_cloner api`; or set `VOICE_CLONER_API` |
| Client shows no tools | wrong Python path or `mcp` not installed in that Python: run `/ABS/PATH/TO/python -m voice_cloner mcp` in a terminal (it should wait silently); check the client's MCP log |
| HTTP 401 from the API | set `VOICE_CLONER_API_KEY` in the server's `env` |
| 401 from the MCP HTTP endpoint | send `Authorization: Bearer <token>` — `VOICE_CLONER_MCP_TOKEN`, or the pairing key in `~/VoiceCloner/.api_key` |
| Job "did not finish within 900 s" | long text: split it, or raise `VOICE_CLONER_MCP_TIMEOUT`; also raise the client's own tool timeout (Codex `tool_timeout_sec`, Gemini `timeout`) |
| "Nothing to retake in this session" | `retake_part` works on the latest `speak` of the same session id; call `speak` first (a restarted API forgets it) |
| `audio_path` refused | must be an existing audio file, not a folder or other file type; trim to under 100 MB |
| `audio_url` "turned off" | start the MCP server with `VOICE_CLONER_MCP_ALLOW_URLS=1`, or pass `audio_path` |
| `audio_url` blocked | local/private hosts need `VOICE_CLONER_MCP_ALLOW_LOCAL_URLS=1`; link-local is never allowed |
| `clone_voice`: "consent must be true" | ask the user to confirm they own the voice or have the speaker's permission, then pass `consent: true` |
| 401 from the Voice Cloner API | the MCP server reads the key from `VOICE_CLONER_API_KEY` or `~/VoiceCloner/.api_key` (same `--home`/`VOICE_CLONER_HOME` as the API) |
| Tunnel gives 421/invalid Host | start with `--allowed-host your.tunnel.domain` |
| Local model ignores tools | use a tool-calling model, or the simpler `python -m voice_cloner agent` loop |
