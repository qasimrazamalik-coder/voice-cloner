# This assistant and local LLMs (Ollama, LM Studio, llama.cpp)

The Assistant answers questions about Voice Cloner from the documentation in `voice_cloner/knowledge/`, your own notes, the README and the changelog. It runs locally. No cloud API is required.

Search keywords (Urdu / Roman Urdu): assistant, chatbot, ollama, lm studio, llama.cpp, local llm, model enable, اسسٹنٹ, چیٹ بوٹ, مقامی ماڈل, enable kaise karein.

## Two modes

1. Extractive mode (default when no language model is reachable). The assistant finds the best passages and shows a short answer made from them, with their headings and numbered steps, labelled as extractive. It never calls the internet.
2. LLM mode. If a local model server is reachable, the assistant sends the retrieved passages to it and streams a written answer with source citations such as [1] and [2].

In both modes the interface is the same: sources arrive first, then text, then a done event.

## How it finds the answer

The documents are split into chunks of roughly 120 to 220 words that keep their heading path and keep numbered steps together. A keyword index (BM25) ranks the chunks. It understands Urdu script and Latin text, and a small Roman Urdu helper maps common words (for example awaz, kab, rokna) to the English terms used in the docs. If an embedding model is available the keyword ranking is combined with embedding similarity.

## Enable Ollama

1. Install Ollama from ollama.com and start it (it listens on http://127.0.0.1:11434).
2. Pull a model: `ollama pull llama3.2` (any chat model works; larger models answer better).
3. Open the Assistant page, or call `GET /api/assistant/status`. With `VOICE_CLONER_LLM=auto` the backend is detected within about 30 seconds (the probe result is cached for 30 s).

## Enable LM Studio

1. In LM Studio load a model and start the local server (default http://127.0.0.1:1234/v1).
2. Reload the Assistant status. The OpenAI-compatible backend is picked automatically.

## Enable llama.cpp

1. Start `llama-server -m model.gguf --port 8080`.
2. The assistant probes http://127.0.0.1:8080/v1.

## Environment variables

| Variable | Meaning |
|---|---|
| `VOICE_CLONER_LLM` | `auto` (default), `ollama`, `openai` or `none` (force extractive mode) |
| `VOICE_CLONER_LLM_URL` | base URL of the server |
| `VOICE_CLONER_LLM_MODEL` | model name; if unset the first available model is used |
| `VOICE_CLONER_LLM_KEY` | API key for OpenAI-compatible servers, sent only as an auth header and never put in prompts |
| `VOICE_CLONER_EMBED_MODEL` | optional embedding model for Ollama (`/api/embeddings`) |

Auto mode probes Ollama first, then LM Studio, then llama.cpp.

## Optional embeddings

Embeddings improve matches for paraphrased questions. Set `VOICE_CLONER_EMBED_MODEL` to an Ollama embedding model (for example `nomic-embed-text` after `ollama pull nomic-embed-text`). If Ollama is not reachable and the `sentence-transformers` package is installed, the same variable is used as a sentence-transformers model name. Embeddings are off unless this variable is set. Embeddings are cached on disk by chunk hash. If neither is available the assistant uses keyword search only and works fine.

## Add your own notes

Put Markdown files in `knowledge/` inside your storage folder (`~/VoiceCloner/knowledge/`), then call `POST /api/assistant/reindex` or restart. They are searched along with the built-in docs.

## Answer language

The assistant is told to answer in the language you used: Urdu, Roman Urdu or English. If the documents do not cover your question it should say so instead of guessing.

## Troubleshooting

- Status says extractive: no model server was reachable. Start Ollama or LM Studio, then retry after 30 s.
- Model answers are off-topic: use a larger model, or ask a narrower question; check the cited sources.
- Slow answers: small models are faster; the first request loads the model.
- Nothing found: ask using words from the UI, such as Studio, Train, Voices.
- Errors mid-answer: the assistant falls back to extractive mode and says so.
