# MCP server and LLM tool control

Status: this feature is being built (build contract, module C). For the authoritative setup and tool list read `docs/MCP.md` in the repository (written by the MCP module owner). This page gives the high-level picture only.

Search keywords (Urdu / Roman Urdu): MCP, agent, tool calling, Claude Desktop, Ollama agent, llm se awaz, ایجنٹ, ٹولز, claude se voice cloner chalana.

## What it is for

It lets an AI assistant use Voice Cloner as a set of tools: list voices, create speech from text, and similar actions. Audio is saved to a local folder (default `~/VoiceCloner/mcp-out`) and the tool returns the file path.

## The pieces (per the contract)

- One tool list: `toolspec.TOOLS` holds every tool as `{name, description, parameters}` in the OpenAI function-calling shape. It is the single source of truth for the MCP server, the Ollama agent and the HTTP route `GET /api/tools`.
- Running a tool: `toolspec.call_tool(name, args, client)` calls the REST API through a small HTTP client, waits for jobs by polling `GET /api/jobs/{id}` with a timeout, saves audio locally and returns a result.
- MCP server: started by a new subcommand, `python -m voice_cloner mcp`, so MCP clients such as Claude Desktop can talk to it.
- Ollama agent: a script, `scripts/ollama_agent.py`, and an `agent` subcommand let a local model use the tools.
- Agent speak: `POST /api/speak` lets an agent speak text aloud in a voice. If no voice is named it uses the voice bound to that client name, then the first voice. `GET/PUT/DELETE /api/bindings` manage the client to voice bindings.

## Typical setup (check docs/MCP.md for exact commands)

1. Start the API: `python -m voice_cloner api`.
2. Start or register the MCP server with `python -m voice_cloner mcp` in your MCP client's config.
3. If the API has a key (`VOICE_CLONER_API_KEY`) the client must send the same key.
4. Ask the assistant to speak something. It will call the speak or generate tool and return the saved file path.

## Safety

- The API has no login by default. Keep it on 127.0.0.1.
- An agent can create audio in any voice in your library. Only keep voices you have permission to use there.
- Do not give an agent your API key in a prompt.

## Troubleshooting

- The tool times out: rendering takes time on a slow GPU; use quality Draft for agent use.
- `GET /api/tools` returns an error: the tool spec module is not installed yet.
- Audio file not found: check the output folder (`~/VoiceCloner/mcp-out` by default).
- Wrong voice used: set a binding for the client name with `PUT /api/bindings`.
