# Export formats, bundles and voice effects

Status: this feature is being built (the build contract, module B1). The routes and presets below come from the contract and are described as planned. Names of buttons in the web UI are not confirmed here; look for an Export menu on finished renders in Studio and History.

Search keywords (Urdu / Roman Urdu): export, mp3 flac ogg opus m4a, download, effects, robotic, radio, echo, deep voice, ایکسپورٹ, فارمیٹ, ڈاؤن لوڈ, اثرات, آواز کے ایفیکٹس.

## What already exists today

Every render is saved in History as a 24 kHz mastered WAV (24-bit PCM, loudness target minus 14 LUFS), an MP3 and a synced SRT subtitle file. The Result card and the History page link to WAV, MP3 and SRT downloads. Batch mode gives one zip of those files for every script.

## Export formats (per the contract)

The export endpoint `GET /api/history/{stamp}/export` returns the audio as an attachment in one of: wav, mp3, flac, ogg, opus, m4a. Options:

- `format`: the container and codec.
- `sample_rate`: one of the sample rates listed by the formats route.
- `normalize`: true or false, loudness normalisation.
- `preset` or `effects`: apply an effects preset by name, or a chain as URL-encoded JSON.
- `preview=true`: returns only the first 8 seconds inline, without an attachment header, for quick listening.

`GET /api/export/formats` lists the formats (id, label, extension, MIME type, whether lossy), the sample rates, the effect presets and the available effect types with their parameters (minimum, maximum, default, label). A UI export menu should be built from that response.

## Bundles

`GET /api/history/{stamp}/bundle?formats=wav,mp3&stems=true&srt=true` returns a zip with the mix in each requested format, the `.srt`, per-sentence stems sliced by the stored sentence spans when present, and an `info.json`. Stems are useful to re-edit one sentence in a video editor.

## Effects presets

Built-in presets (from the contract): Robotic, Radio, Echo Chamber, Deep Voice, Warm Narrator, Podcast Clean. An effects chain is an ordered list of `{type, params}` items. You can save your own preset with `POST /api/effects/presets` (body: name and chain) and delete it with `DELETE /api/effects/presets/{name}`. Custom presets are stored in `effects_presets.json` inside your storage folder.

## Applying effects safely

`POST /api/effects/apply` with `{stamp, preset?, chain?, label?}` creates a new History entry. The original render is never changed. The new entry's metadata records its `parent` and the `effects` applied, so you can always go back to the clean version. It returns the new stamp and its files (wav, optional mp3, optional srt).

## Step by step (expected workflow)

1. Render something in Studio, or open an item in History.
2. Open the export or effects controls on that item.
3. Pick a preset such as Warm Narrator, or build a chain.
4. Press preview to hear the first 8 seconds.
5. Choose a format and sample rate, then download, or apply to create a new History entry.

## Tips

- For video editing or further processing keep WAV or FLAC (lossless).
- MP3, ogg, opus and m4a are lossy; use them for sharing.
- Use Podcast Clean or Warm Narrator for speech; Robotic, Radio and Echo Chamber are character effects.
- Try an effect on preview before applying it.

## Troubleshooting

- Export route returns 404: the module may not be installed yet; the server logs "module routes_audio not installed" in that case.
- A format is missing or fails: the current MP3 copy is written through the soundfile library and is skipped (with a console note) when that build lacks MP3 support. Other formats may need extra encoders; I could not confirm which, so check the server console message.
- Effect sounds too strong: reduce the parameter or choose a gentler preset, and remember the original is untouched.
