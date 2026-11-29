# Cloning a voice: reference recording, quality report and reference text

A voice in Voice Cloner is a short reference clip (`ref.wav`), the exact words spoken in it (`ref.txt`), and a cached model prompt (`prompt.pt`). Everything is stored under `VOICES/<name>/` in your storage folder. The quality of the clone depends mostly on the reference clip.

Search keywords (Urdu / Roman Urdu): awaz clone karna, apni awaz record, reference clip, آواز کلون کیسے کریں, ریفرنس ریکارڈنگ, ref text, denoise.

## Recording a good reference

| Do | Avoid |
|---|---|
| 5 to 10 seconds of natural speech, one speaker | music, echo, other voices |
| quiet room, phone or mic 15 to 20 cm away | shouting or whispering |
| a clip in the same language you will generate (Urdu clip for Urdu output) | a reference in another language, the clone inherits its accent |
| type the exact words of the clip | wrong transcripts |

The Voices page hint says 8 to 20 seconds of one speaker is the best result. Under 3 seconds the quality report fails the clip, and the engine refuses clips shorter than about 1.5 seconds outright.

## Add a voice, step by step

Urdu: آواز کلون کیسے کریں. Roman Urdu: awaz clone kaise karein.

1. Open Voices. In the Add a voice card type a Name, for example `ali-narrator`. Names are cleaned to letters, digits, dash and underscore.
2. Pick the Language of the clip (Urdu or English).
3. Under Recording choose an audio or video file. The upload is analysed immediately.
4. Read the quality report (below).
5. In What is said in the clip (optional) type the exact words. If you leave it empty the app uses the transcript it found automatically, or transcribes the clip with Whisper.
6. Leave Clean noise before saving on unless the clip is already studio quality.
7. Press Save voice. The progress bar finishes with a Saved message.
8. The voice appears in the Voice library list. Click it to select it for Studio and Live, play the clip and see its report again.

## Long recordings

If you upload a clip longer than about 12 seconds and Whisper is available, the app picks the clearest 5 to 10 second stretch that starts and ends on pauses and uses its exact transcript. Otherwise it keeps the first 10 seconds. The chosen clip is cleaned, trimmed of silence and peak-normalised.

## What the Clip quality report means

The grade at the top is Great, OK or Poor. It lists checks:

- Length: under 3 s is an error (record at least 5 s); 3 to 5 s is usable; 5 to 15 s is good; longer than 15 s is fine because the clearest 5 to 10 s is picked.
- Background: a signal-to-noise ratio of about 25 dB or more is clean; 15 to 25 dB is some noise (keep denoise on); under 15 dB is noisy, re-record somewhere quieter.
- Clipping: more than 0.1 percent of samples at full scale means distortion; record a little further from the mic.
- Level: a speech level below about minus 35 dB means very quiet; speak closer.

## Reference text

The words in `ref.txt` help the model align the clip. A matching transcript improves accuracy; a wrong one hurts. For Urdu type in Urdu script. If you are unsure, let the app transcribe and read it over; you can only change it by saving the voice again with the correct text.

## Denoise

Clean noise before saving applies spectral noise reduction (the `noisereduce` package, strength 0.8). If that package is missing the step is skipped silently and the clip is used as recorded. Studio also has Clean the reference, which controls the same cleaning when a clip is used directly.

## Several reference clips per voice

The API supports candidate clips: add more clips to one voice, score them against each other by rendering sample sentences, and apply the winner. The old reference is kept as a candidate so you can undo. This lives in the API (`/api/voices/{name}/candidates`); the web UI page does not expose buttons for it in the files inspected.

## Troubleshooting

- Voice sounds like a different accent: the reference language did not match the output language.
- Robotic or muffled: re-record closer to the mic, or turn Clean noise off if denoise removed too much.
- Words mispronounced: add a pronunciation rule in Settings (see the generating speech guide).
- Save voice fails with "too short": use at least 3 seconds, ideally 5 to 10.
