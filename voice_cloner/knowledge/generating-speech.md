# Generating speech in the Studio

The Studio turns a script into mastered audio. Each part (sentence or packed group of sentences) is rendered several times in one GPU batch, and the best take is picked by two judges: Whisper checks the words, WavLM checks the voice.

Search keywords (Urdu / Roman Urdu): awaz banana, script render, quality preset, speed, pause, retake, badge, tez, slow, آواز بنانا, اسکرپٹ, رفتار, ٹھہراؤ, ریٹیک.

## Basic steps

1. Open Studio (the home page).
2. In the shared bar at the top pick the Voice, Language (Urdu or English), Speech model, Fine-tuned adapter, and whether Auto-fix weak parts is on. These choices are remembered in the browser and shared by Studio, Live and Compare.
3. Type or paste the script in the Script box. Urdu text boxes are right-to-left. A script autosaves; use Restore saved draft to bring it back.
4. On the right, set Quality, Style, Speed, Pauses and Clean the reference.
5. Press Render. Progress and a Cancel button show while it works.
6. In Result, play the waveform (each sentence is a coloured band; click to jump), read the badges, and download WAV, MP3 or SRT.

## Quality presets

| Preset | Takes per part | Diffusion steps |
|---|---|---|
| Draft, fast preview | 1 | 16 |
| Final, best quality | 3 | 32 |
| Max, slowest and cleanest | 5 | 48 |

More takes means more chances to get a good one; the judges pick the best. Each take uses a slightly different speed (1.00, 0.97, 1.03, 0.95, 1.05 times your speed).

## Styles, speed and pauses

| Style | Speed | Pause scale |
|---|---|---|
| Natural | 1.00 | 1.00 |
| Reel narration | 1.05 | 0.80 |
| Calm explainer | 0.95 | 1.20 |
| Energetic | 1.10 | 0.70 |

To make the speech faster raise the Speed slider; to make it slower lower it. The Speed slider runs 0.7 to 1.3 and Pauses 0.4 to 2.0. Base pauses between parts: comma 0.20 s, semicolon or colon 0.28 s, full stop 0.45 s, exclamation or question mark 0.48 s, new paragraph 0.80 s, scaled by the Pauses value. Line breaks start a new paragraph. Long sentences are split near 200 characters, preferably at a comma.

## Numbers, dates, money and symbols

Before speaking, text is prepared so it is read the way people say it:

- Digits become words in the output language: 2026 becomes دو ہزار چھبیس in Urdu; 45% becomes پینتالیس فیصد; decimals use اعشاریہ; Urdu and Arabic-Indic digits are accepted; commas inside numbers are removed.
- Dates are read day first: 15/03/2026 is the 15th of March 2026.
- Clock times: 8:30 is read as eight thirty in the output language ("8 بج کر 30 منٹ" in Urdu).
- Money: Rs., PKR and the rupee sign become rupees (روپے); a dollar sign becomes dollars (ڈالر).
- Titles: Dr., Mr., Mrs., Ms., Prof. are spoken as words.
- Arabic-keyboard letters are normalised to standard Urdu letters, and invisible marks are stripped.

## Pronunciation rules

In Settings, Pronunciation rules, write one rule per line as `written = how it should be spoken`, for example `Claude = کلاڈ`. Rules apply to every render, match whole words, ignore case, and longer rules win. Use Preview how it will be spoken to see the final text. Rules are stored in the pronunciation file in your storage folder.

## Batch

Turn on Batch (many scripts to zip), paste many scripts separated by a line containing only `---` (three or more dashes or equals signs), and press Render batch. You get one zip with WAV, MP3 and SRT for every script plus a table showing each script's worst badge.

## Badges and what the judge heard

| Badge | Meaning |
|---|---|
| 🟢 Strong | word error 5 percent or less and voice match 0.80 or more |
| 🟡 Fair | in between |
| 🔴 Weak | word error above 15 percent or voice match below 0.70 |
| ⚪ Unscored | the judges could not load, so nothing was scored |

For parts that are not green the list shows "The judge heard:" with what Whisper transcribed, so you can see where the speech went wrong. The score of a take is voice match minus 1.5 times word error.

## Retake a part (redo one sentence that sounded wrong)

1. Click the part in the result list (or the waveform band).
2. Edit its text in the box under the audio if you want to rephrase.
3. Press Re-record part N. A retake uses at least 3 takes.

## What Auto-fix does for weak parts

With Auto-fix weak parts on and Quality above Draft, a 🔴 part is retried with 5 takes and 16 more steps, then split at a comma (or the middle) and rendered as two halves, and each step is kept only if it scores better. Parts still red are redone on the other registered models. See the models guide.

## Troubleshooting

- Wrong word in Urdu: add a pronunciation rule, or rephrase.
- Part marked ⚪: the judges are unavailable; check Settings, Run self-test.
- Out of memory: lower quality; the engine already falls back to one take at a time.
- Render stuck in the queue: only one GPU job runs at a time; progress shows how many jobs are ahead.
