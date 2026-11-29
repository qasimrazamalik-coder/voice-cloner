# Privacy, consent and responsible use

Search keywords (Urdu / Roman Urdu): privacy, consent, ijazat, ethics, deepfake, ذاتی معلومات, رضامندی, اجازت, کسی کی آواز, local processing.

## Consent comes first

Clone only your own voice, or the voice of a person who has clearly given you permission. Do not use Voice Cloner to impersonate people, to deceive, to defraud, or to bypass voice-based security (for example phone banking voice checks). Do not use a voice of a public figure, a colleague or a relative without their explicit agreement.

Many countries regulate synthetic media. Label AI-generated audio where appropriate, for example in a description or on screen. The author is not responsible for misuse.

## Good practice before cloning someone else

1. Ask the person. Say what the voice will be used for.
2. Keep a written or recorded agreement, including where it may be published.
3. Store the voice folder and any exported profile safely, because it is enough to imitate the person.
4. Delete the voice when the agreement ends.
5. Do not upload other people's voice recordings to public GitHub issues.

## Local-only processing (is my voice data sent to the cloud or internet?)

- Rendering, judging with Whisper and WavLM, training and transcription all run on your own machine or your own Colab session.
- Voices, adapters, datasets, history and captures live in your storage folder (`~/VoiceCloner` by default).
- The models are downloaded from Hugging Face on first use. After that, audio and text are not sent to a third party by the app itself.
- The assistant answers from local documentation. In extractive mode it makes no network calls. In LLM mode it talks only to the model server you run locally (Ollama, LM Studio or llama.cpp) unless you point `VOICE_CLONER_LLM_URL` to a remote server yourself; then your questions go there. The API key is never placed in prompts.

## Securing the API

The API has no login by default and is for one person on 127.0.0.1. If you share it, set `VOICE_CLONER_API_KEY`, keep it on a trusted network, and put real authentication in front of it before exposing it. The key is a light guard, not a full login system. Each browser has its own render session.

## Colab note

On Google Colab your files live in your Google Drive and the session runs on Google's machines. If that is a concern for a sensitive voice, run locally.

## Voice profiles and agents

A voice profile zip, or a voice available to an MCP agent, can be used to produce speech in that voice. Share these only with people who are allowed to use the voice, and remove voices you do not have permission to keep.

## If someone misuses a voice

Stop sharing the voice, delete the voice folder and any exported zips, and report impersonation to the platform where the audio was posted.
