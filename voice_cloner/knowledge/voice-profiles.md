# Voice profiles: export and import

Status: this feature is being built (build contract, module B2). The format below is from the contract.

Search keywords (Urdu / Roman Urdu): voice profile, export voice, import voice, backup, share voice, آواز ایکسپورٹ, امپورٹ, بیک اپ, آواز منتقل کرنا.

## What a voice profile is

A voice profile is a zip file of one voice from your Voice library. It lets you back it up, move it to another computer or Colab, or share it with someone who has permission to use that voice.

## What is inside the zip

Per the contract the export contains:

- `ref.wav`: the reference clip
- `ref.txt`: the exact words spoken in it
- `voice.json`: metadata about the voice
- candidate reference clips, if the voice has any

The cached model prompt (`prompt.pt`) is not listed, so it is rebuilt from the clip on the receiving machine. Trained adapters are separate; download an adapter from the Train page, Your adapters, Download .zip.

## Export a voice

`GET /api/voices/{name}/export` returns the zip. In the web UI look for an Export action next to the voice on the Voices page.

1. Open Voices.
2. Select the voice in the Voice library.
3. Press the export action and save the zip.

## Import a voice

`POST /api/voices/import` takes a zip file and `overwrite=false` by default and returns the voice name and the updated voice list.

1. Open Voices.
2. Choose the import action and select the zip.
3. If a voice with that name already exists, tick overwrite or rename first; with overwrite off the import will not replace it.
4. The voice appears in the library and in the shared Voice menu.

The import is defensive. It rejects zip-slip paths (entries that try to escape the folder), absurd sizes and archives that have no `ref.wav`.

## Moving a voice by hand

Voices are plain folders in `VOICES/<name>/` under your storage folder. Copying a whole folder to another machine's storage also works. The cached `prompt.pt` is only valid for the base model; it is rebuilt if it cannot be read.

## Privacy and consent

A voice profile contains a person's voice. Only export or share profiles of your own voice or of voices you have clear permission to use. Treat the zip like a password to that voice. See the privacy and ethics guide.

## Troubleshooting

- Import says missing ref.wav: the zip must contain `ref.wav` at its top level.
- Import refuses a large file: there are size limits, and `VOICE_CLONER_MAX_UPLOAD_MB` limits uploads.
- Name already exists: use overwrite deliberately or rename the folder.
- Imported voice sounds different: the speech model or Clean noise settings differ; also check that you use the same model.
