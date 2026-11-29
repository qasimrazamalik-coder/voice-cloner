# Urdu tips: script, numbers, English words and pronunciation

Voice Cloner writes and speaks Urdu in normal Urdu script (Nastaliq-style text, right-to-left). OmniVoice covers about 211 hours of Urdu training data, so common speech works well and rare words may need help.

Search keywords (Urdu / Roman Urdu): urdu likhna, urdu tips, uchcharan, talaffuz, اردو، تلفظ، اعداد، انگریزی الفاظ، roman urdu, hindi nahi.

## Write Urdu in Urdu script

1. Set Language to Urdu in the shared bar.
2. Type or paste the script in Urdu letters. Roman Urdu (Latin letters) is not read as Urdu; the model would treat it as English text.
3. Use Urdu punctuation: the Urdu full stop ۔ and question mark ؟ and comma ،. They control sentence splitting and the length of pauses (the full stop is 0.45 s, the comma 0.20 s).
4. End each sentence with ۔ so that parts split cleanly.

Arabic-keyboard letter variants (ي ك ى ە) are converted to the standard Urdu letters (ی ک ہ) automatically, and invisible direction marks are removed.

## Numbers, money, dates and time in Urdu

- Digits are spoken as Urdu words: 2026 is دو ہزار چھبیس, 24 is چوبیس, lakh and crore style numbers are handled by the number reader.
- Percent: 45% is پینتالیس فیصد.
- Decimals: 3.5 is read with اعشاریہ.
- Rs. 1,500 or PKR 1500 become روپے, and $ amounts become ڈالر.
- Time: 8:30 becomes "8 بج کر 30 منٹ" and 3:00 becomes "3 بجے".
- Dates are day first: 15/03/2026 is 15 مارچ 2026.
- Titles: Dr. becomes ڈاکٹر, Mr. مسٹر, Mrs. مسز, Ms. مس, Prof. پروفیسر.

You can write numbers either as digits or in words. If a number sounds wrong, spell it out in words.

## English words inside Urdu text

English words (names, brands, Laptop, Mobile) in the middle of Urdu text are the most common source of mispronunciation. Fix them with a pronunciation rule:

1. Open Settings.
2. In Pronunciation rules add a line such as `Claude = کلاڈ` or `Laptop = لیپ ٹاپ`.
3. Press Save rules.
4. Type a sample in the probe box and press Preview how it will be spoken to see the replaced text.
5. Render again.

Rules match whole words, ignore case and apply to every render. The longest rule is applied first.

## Tashkeel and spelling

Adding a zeer or zabar is not needed for ordinary words. If a rare name or loan word is wrong, spell it phonetically in a rule, for example write the name the way you want it sounded.

## Reference clip language

Use an Urdu reference clip for Urdu output. A reference clip in another language makes the clone inherit that accent. For the best results keep the reference text in Urdu script too.

## Speech to cloned voice in Urdu

On the Live page, speaking into the mic keeps Urdu as Urdu script. Whisper often labels spoken Urdu as Hindi and writes Devanagari; Voice Cloner detects that and re-transcribes as Urdu, so the output stays in Urdu. If you set You speak to Urdu explicitly this is avoided.

## Judges and Urdu

The judge compares what Whisper heard with what was meant. Whisper makes mistakes on Urdu too, so a 🟡 part can still sound fine. Play the part before retaking it. The judged text is normalised (diacritics removed, letter variants merged) before comparing.

## Troubleshooting

- A word is stressed wrongly: add a pronunciation rule with a different spelling.
- English words sound Urdu-accented: that is expected unless the reference clip speaks English clearly; consider a rule with a phonetic Urdu spelling.
- Output is in Devanagari: that only happens in transcription; generated text is always the script you typed.
- Very long sentences fail more often: split them with commas or full stops.
