# Speech models and automatic fallbacks

Voice Cloner can use more than one speech model. You pick one in the shared bar (Speech model), or leave it on Auto.

Search keywords (Urdu / Roman Urdu): model, fallback, OmniVoice, community Urdu model, mojooda model, بیک اپ ماڈل, ماڈل منتخب کریں, extra models.

## Registered models

| Label | Model id | Languages |
|---|---|---|
| OmniVoice, base (600+ languages) | `k2-fsa/OmniVoice` (or `VOICE_CLONER_MODEL`) | Urdu, English |
| OmniVoice, Urdu fine-tune (community, 3 h) | `mlwithabdullah/omnivoice-urdu-3h` | Urdu, English |

The default option is "Auto, best model, with fallbacks": the first registered model that supports the language is tried first, the others are fallbacks.

Add your own models with an environment variable before starting the app or API:

`VOICE_CLONER_EXTRA_MODELS="My model=org/repo,Other=/path/to/checkpoint"`

Each item is `Label=huggingface-id-or-local-path`, separated by commas. Extra models are registered for both Urdu and English. You can also pass a raw Hugging Face id or local path on the command line with `--model`.

## How the chain works

1. The chain is the chosen model first, then every other registered model that supports the language (if fallback is on).
2. The first model in the chain that can be downloaded and loaded is used. A model that fails to load is skipped with a warning in the server console.
3. After rendering, parts still marked 🔴 are redone on the next models in the chain, one model load each, using at least 3 takes. A result is kept only if it scores better than what the part already had.
4. The result report and the history entry record which model produced each part.

## Auto-fix weak parts toggle

The Auto-fix weak parts switch in the shared bar controls retries and fallbacks. With it off, only the best of the takes is used, no escalation. On the command line, `--no-fallback` does the same. Draft quality uses one take, so there is nothing to escalate.

## Pinning a model

If you pick a specific model instead of Auto, the hint says only this model is used first. With fallback on, the others are still tried for weak parts.

## Adapters and the base model

A trained adapter only works with the base model, so when an adapter is selected the chain is the base model only and no fallbacks run. Selecting a different model with an adapter gives the error "A trained adapter only works with the base model it was trained on".

A voice's saved prompt (`prompt.pt`) is reused only on the base model; other models rebuild the prompt from the reference clip.

## Comparing models

Open Compare, type a few sentences, set model and adapter for setup A and B, and press Compare. A renders first, then B. Each side shows an audio player, summary tiles (Voice match, Word error, Weak parts) and per-sentence badges. Use it to see whether the Urdu fine-tune or an adapter actually helps your voice.

## Memory and speed

Only one model is loaded at a time. Switching models unloads the previous one, so a fallback pass costs a model load. `POST /api/models/unload` frees memory without deleting downloads; the next job reloads what it needs.

## Troubleshooting

- "No speech model could be loaded": check internet access for the first download, disk space and GPU memory; the error lists each model's failure.
- A community model is slow to start: first use downloads it.
- Results differ between models: use Compare or the eval command to measure instead of guessing.
