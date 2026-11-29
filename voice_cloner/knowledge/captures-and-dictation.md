# Captures, transcription and dictation

Status: this feature is being built (build contract, module B2). The description follows the contract; exact page and button names are not confirmed. Check the Captures page in the navigation once it ships.

Search keywords (Urdu / Roman Urdu): capture, dictation, transcribe, mic, awaz likhna, تحریر, ٹرانسکرپشن, ڈکٹیشن, ریکارڈنگ سے ٹیکسٹ, promote to voice.

## What a capture is

A capture is a saved audio recording plus its transcript. Each one has an id, created time, duration, text, language, source (upload, mic or dictation), a title and a favourite flag. Files are stored as `captures/{id}.wav` and `{id}.json` in your storage folder, so they stay on your machine.

## Transcribing audio

`POST /api/transcribe` takes a file upload, a language (Auto, Urdu or English) and a flag `save=true` to keep it. It starts a job and the result contains the text, timed segments (start, end, text), the language and duration. Transcription uses Whisper locally, the same engine the app already uses to judge speech. Urdu is transcribed in Urdu script.

## Managing captures

- List: `GET /api/captures`.
- Read, edit or delete one: `GET`, `PUT` (text, title, favorite) and `DELETE` on `/api/captures/{id}`.
- Play the audio: `GET /api/captures/{id}/audio`.
- Re-run transcription in another language: `POST /api/captures/{id}/retranscribe` with the language.

## Promote a capture to a voice

`POST /api/captures/{id}/promote` with a name, language and denoise flag creates a voice from the capture's audio and its transcript. This is a quick way to turn a good recording into a clone: record yourself, correct the transcript, then promote.

## Dictation

Dictation records from the microphone and turns speech into text that you can edit and save as a capture with source `dictation`. The text can then be pasted into the Studio script box. Because it runs locally, nothing leaves your computer.

## Step by step (expected workflow)

1. Open the Captures page.
2. Choose Upload, or press the mic to record or dictate. Pick Auto, Urdu or English.
3. Wait for the job to finish. Read the transcript and fix errors in the text box.
4. Save, set a title, mark it as a favourite if needed.
5. To clone the voice, press the promote action, enter a name and language, and wait for the job.
6. Use the new voice in the Studio.

## Tips

- Pick the language explicitly for short or mixed recordings; Auto can guess Urdu as Hindi. The app corrects this for Live speech, but check captures.
- Quiet audio, close to the microphone, transcribes best.
- Edit the transcript before promoting; the transcript becomes the reference text of the voice.

## Troubleshooting

- Transcription fails: Whisper must load. Run Settings, Run self-test.
- Empty text: the recording was silent or too quiet.
- Captures route returns 404: the module may not be installed; the server logs that its routes are skipped.
- Upload rejected as too large: the limit is `VOICE_CLONER_MAX_UPLOAD_MB`, default 300.
