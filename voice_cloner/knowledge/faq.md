# Frequently asked questions

Search keywords (Urdu / Roman Urdu): faq, sawal jawab, aksar pooche jane wale sawalat, عام سوالات, free hai, offline, languages.

## What is Voice Cloner?

A free, open-source studio that clones a voice from a short clip and speaks Urdu or English text in it. It is built on the OmniVoice model.

## Is it free? Does it work offline?

It is free (MIT license). Model weights keep their own licenses (OmniVoice is Apache-2.0). Models are downloaded on first use; after that everything runs on your own machine or your Colab session. The assistant also works offline in extractive mode.

## Which languages are supported?

The interface offers Urdu and English. OmniVoice itself covers 646 languages, with about 211 hours of Urdu training data.

## How long should the reference clip be?

5 to 10 seconds of clean speech from one speaker. Under 3 seconds is rejected as too short by the quality report.

## Do I need a GPU?

Yes for real use; about 8 GB of VRAM or more is recommended. Free Google Colab with a T4 works. Without a GPU the web app warns you.

## What do 🟢 🟡 🔴 ⚪ mean?

Strong, fair, weak, and unscored. Green is word error of 5 percent or less and voice match of 0.80 or more; red is word error above 15 percent or voice match below 0.70.

## How much audio do I need to train a voice?

About 15 to 60 minutes (minutes of audio) of clean speech from one person. Under 10 minutes a LoRA usually overfits or changes nothing.

## Can I train my own voice?

Yes, on the Train page with 15 to 60 minutes of one speaker. You get a small LoRA adapter. See the fine-tuning guide.

## How do I make a model say a name correctly?

Add a pronunciation rule in Settings, for example `Claude = کلاڈ`.

## How do I make many audios at once?

Turn on Batch in the Studio and separate scripts with a line containing only `---`. You get one zip.

## Is it real-time?

Not zero latency. Live streams sentence by sentence; the first audio arrives after about the first sentence.

## Where are my files?

In `~/VoiceCloner` unless you set `--home` or `VOICE_CLONER_HOME`. On Colab they go to `MyDrive/VoiceCloner/`. Subfolders hold voices, adapters, datasets and history.

## Can I use it from code or an AI agent?

Yes. The HTTP API is documented at `/docs`. The MCP server and agent tools are described in the MCP guide, per the build contract.

## How is my privacy protected?

Everything is processed locally. See the privacy and ethics guide.

## Can I clone any voice I find?

No. Clone only your own voice or voices you have clear permission to use. See the privacy and ethics guide.

## What are the known limitations?

Streaming is sentence by sentence, not zero latency. Urdu quality depends on OmniVoice's Urdu data, so rare words may need a pronunciation rule. Free Colab sessions time out, but Drive files stay. Full-model fine-tuning is not exposed.

## How do I run the tests?

`pip install pytest numpy pandas fastapi httpx python-multipart uvicorn`, then `pytest -q`. The suite runs on a CPU with stand-ins for the models.

## How do I contribute or report an issue?

Open an issue or pull request on GitHub. See CONTRIBUTING. Bug reports should include the self-test output and where you ran it.
