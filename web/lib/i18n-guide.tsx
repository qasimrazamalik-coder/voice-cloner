import { COLAB_URL, DOCS_URL, REPO_URL } from "./api";
import { A, Bullets, C, Cmd, ColabButton, H3, K, Steps, Tip, Warn } from "@/components/GuideBits";

/** The guide's text, one entry per section, in display order. `guideUr` is typed from `guideEn`, so a missing section fails the build.
 *  Commands, paths and Colab's own menu names (Colab is in English) stay as they are in both languages. */
export const guideEn = {
    what: {
      title: "What this is and what you need",
      body: <>
        <p>Voice Cloner copies a voice from a short recording and then speaks any Urdu or English text in that voice. It also checks every sentence it makes and redoes the weak ones.</p>
        <p>This website is only the <strong>studio</strong> (the buttons and players). The actual voice engine — the <strong>backend</strong> — needs a graphics card (GPU). You start it yourself, and this page connects to it. Your audio stays on that machine.</p>
        <Bullets>
          <li><strong>Easiest:</strong> free Google Colab — a GPU in your browser. You only need a Google account.</li>
          <li><strong>Or:</strong> your own Windows/Linux PC with an NVIDIA graphics card (about 8 GB of video memory or more is comfortable) and Python 3.10+.</li>
          <li>A clean recording of the voice you want (10–30 seconds), and permission from that person (see <A href="#privacy">Privacy and consent</A>).</li>
        </Bullets>
      </>,
    },
    start: {
      title: "Start the backend",
      body: <>
        <H3 first>Option A — Google Colab (free, recommended)</H3>
        <ColabButton href={COLAB_URL}>Open in Google Colab</ColabButton>
        <Steps>
          <li>Click <K>Open in Google Colab</K> above and sign in with your Google account.</li>
          <li>In the menu choose <K>Runtime</K> → <K>Change runtime type</K> → select <K>T4 GPU</K> → <K>Save</K>.</li>
          <li>Choose <K>Runtime</K> → <K>Run all</K>. If Colab warns that the notebook is not from Google, click <K>Run anyway</K>.</li>
          <li>When asked, allow access to <strong>Google Drive</strong> — your voices, adapters and audio are saved in <C>MyDrive/VoiceCloner</C> so they survive the next session. If Colab asks to restart the session after installing, restart and choose <K>Run all</K> again.</li>
          <li>Wait. The first run installs everything and downloads the models (about 5–10 minutes). Keep the tab open.</li>
          <li>A link appears that ends in <C>#api=…</C>. Click it. This studio opens and asks you to confirm the address — check it is the link you just started and press <K>Connect</K>. The pill at the top turns to <K>Connected</K>.</li>
        </Steps>
        <Tip>Free Colab stops after some time without activity, and the link changes every time you start it. If the studio says “Not connected”, run the notebook again and open the new link.</Tip>
        <p className="text-xs text-mute">Seeing a <C>gradio.live</C> link instead? Cell 3 has <C>MODE = &quot;gradio&quot;</C> set, which starts the older all-in-one app. Change it back to <C>MODE = &quot;studio&quot;</C> and run cell 3 again to get the <C>#api=…</C> link.</p>

        <H3>Option B — your own PC</H3>
        <p>Install <A href="https://www.python.org/downloads/">Python</A> 3.10 or newer first. Then get the project: <A href={`${REPO_URL}/archive/refs/heads/main.zip`}>download the ZIP</A> from GitHub and unzip it, or, if you have <A href="https://git-scm.com/downloads">Git</A>:</p>
        <Cmd label="download the project" code={`git clone ${REPO_URL}\ncd voice-cloner`} />
        <Steps>
          <li><strong>Windows:</strong> open the project folder and double-click <C>start-windows.bat</C>.</li>
          <li><strong>Mac / Linux:</strong> open a terminal in the project folder and run <C>./start-mac-linux.sh</C>.</li>
          <li>The first run installs everything and downloads the models — this takes several minutes. Leave the window open.</li>
          <li>When it is ready, your browser opens this studio with the connect link. Press <K>Connect</K> in the box that asks to confirm the address — the pill at the top turns to <K>Connected</K>.</li>
        </Steps>
        <p>Prefer typing commands? Install once, then start the backend; <C>--open</C> opens the studio with the connect link for you:</p>
        <Cmd label="install" code="pip install -r requirements.txt -r requirements-api.txt" />
        <Cmd label="start the backend" code="python -m voice_cloner api --open" />
        <p>Leave that window open while you use the studio. Your browser may ask to <strong>allow access to devices on your local network</strong> — choose <K>Allow</K>; that is how this website reaches the backend on your own computer.</p>
        <p>Using the studio from another device (your phone, or a different computer)? Start it like this instead and open the link it prints:</p>
        <Cmd label="start with a shareable link" code="python -m voice_cloner up" />
        <p>You can also paste any backend address by hand in <A href="/settings">Settings</A> → <K>Backend address</K>.</p>
      </>,
    },
    voice: {
      title: "Create a voice",
      body: <>
        <Steps>
          <li>Open <A href="/voices">Voices</A> → <K>Add a voice</K>.</li>
          <li>Give it a <K>Name</K> (for example <C>ali</C>), choose the <K>Language of the clip</K>, and add the <K>Recording</K>.</li>
          <li>In <K>What is said in the clip</K> type exactly the words spoken. It is optional, but it clearly improves accuracy.</li>
          <li>Click <K>Save voice</K>. The voice now appears in every page’s voice list.</li>
        </Steps>
        <Tip>Best recording: 10–30 seconds of one person, quiet room, no music or echo, normal speaking speed. A phone voice note in a quiet room works well. Keep <K>Clean noise before saving</K> on if there is a little background hum.</Tip>
        <p>You can also make a voice from anything you recorded in <A href="/captures">Captures</A> (<K>Use as voice</K>), and move voices between computers with <K>Export profile</K> / <K>Import a voice profile</K>.</p>
      </>,
    },
    generate: {
      title: "Generate speech",
      body: <>
        <Steps>
          <li>Open the <A href="/">Studio</A>. Pick the <K>Voice</K> and <K>Language</K> at the top.</li>
          <li>Write or paste your text in <K>Script</K>. A blank line starts a new paragraph. You can also press <K>Dictate</K> and speak.</li>
          <li>Choose <K>Quality</K>: <strong>Draft</strong> is fast for checking, <strong>Final</strong> makes 3 takes per sentence and keeps the best, <strong>Max</strong> makes 5 takes (slowest, cleanest).</li>
          <li>Optional: pick a <K>Style</K> (Natural, Reel narration, Calm explainer, Energetic) and adjust <K>Speed</K> and <K>Pauses</K>.</li>
          <li>Click <K>Render</K>. Every sentence gets a colour: 🟢 strong, 🟡 fair, 🔴 weak.</li>
        </Steps>
        <p><strong>Fixing one sentence:</strong> click a weak part (in the list or on the waveform), edit its text if needed, and press <K>Re-record part N</K>. Only that sentence is redone. Keep <K>Auto-fix weak parts</K> on so weak sentences are retried automatically with backup models.</p>
        <p>Have many scripts? Turn on <K>Batch (many scripts → zip)</K> and separate scripts with a line containing only <C>---</C>.</p>
      </>,
    },
    multi: {
      title: "Multi-voice",
      body: <>
        <p>Open <A href="/multi">Multi-voice</A>. It has two modes:</p>
        <Bullets>
          <li><strong>Simultaneous — same text, many voices:</strong> tick 2 to 8 voices, write one text, and each voice says it. Good for choosing the best voice or making a chorus. Turn on <K>Also make one track with all voices speaking together</K> for a mixed track.</li>
          <li><strong>Consecutive — dialogue / script:</strong> each row is one line with its own speaker, spoken in order — for conversations, dramas and ads. Use the arrows to reorder and set the <K>Gap between lines</K>.</li>
        </Bullets>
        <p>Instead of filling rows by hand, open <K>Paste script</K> and paste lines in this format (the name before the colon must be one of your voice names; capital letters don’t matter):</p>
        <Cmd label="example script" code={"Ali: Assalam o alaikum, kaise hain aap?\nSara: Walaikum assalam, main theek hoon.\nAli: Aaj ka plan kya hai?"} />
        <p>Lines whose name doesn’t match a voice are listed so you can fix them. You get the whole dialogue as WAV/MP3, subtitles (SRT), a text file, and each line separately.</p>
      </>,
    },
    advanced: {
      title: "Advanced cloning settings",
      body: <>
        <p>On the Studio and Multi-voice pages there is a folded <K>Advanced cloning</K> section. You don’t need it for normal use — the <K>Quality</K> choice already sets good values. Open it only if results sound off.</p>
        <Bullets>
          <li><strong>Auto</strong> means “follow the quality preset”. Nothing is sent for a setting until you change it.</li>
          <li>Each control has a one-line explanation under it. Change one thing at a time, render the same short text again, and compare.</li>
          <li>Your choices are saved in this browser. Use <K>Reset all to defaults</K> to go back.</li>
        </Bullets>
        <p>The exact list of settings comes from your backend, so a newer backend may show more options.</p>
      </>,
    },
    finetune: {
      title: "Fine-tuning (train your own adapter)",
      body: <>
        <p>Cloning from 10–30 seconds already works. Fine-tuning teaches the model one voice more deeply and needs much more audio. Open <A href="/train">Train</A>:</p>
        <Steps>
          <li><strong>Prepare your recordings:</strong> upload 15+ minutes of clean speech from one person (30–60 minutes is better). Long files are cut and transcribed automatically.</li>
          <li><strong>Check the transcripts:</strong> fix wrong words — wrong text teaches wrong sounds. Flagged clips are shown first. Press <K>Save fixes</K>.</li>
          <li><strong>Fine-tune:</strong> the defaults are good. Rough guide: about 800 steps and rank 16 for ~15 min of data, 1500 steps and rank 32 for 20–40 min, 3000 steps and rank 64 for 40+ min. The estimate under the button shows the expected time.</li>
          <li><strong>Pick the best checkpoint:</strong> <K>Compare checkpoints</K> renders test sentences with each saved checkpoint and keeps the winner. Then pick the adapter in the Studio under <K>Fine-tuned adapter</K>.</li>
        </Steps>
        <p><K>Advanced training settings</K> (folded, under the Train button) expose LoRA alpha, dropout, batch size, gradient accumulation, warm-up and checkpoint interval — each with a note on when to change it. Common case: if you get “out of memory”, lower <strong>Batch size</strong> and raise <strong>Gradient accumulation</strong>.</p>
        <p>Use <A href="/compare">Compare</A> to hear the same text with and without your adapter, side by side with scores.</p>
      </>,
    },
    more: {
      title: "Live, Captures, Assistant and exports",
      body: <>
        <Bullets>
          <li><A href="/live">Live</A> — <K>Text → voice</K> starts playing as soon as the first sentence is ready; <K>Your speech → cloned voice</K> lets you speak and hear it back in the chosen voice (pick English output to translate).</li>
          <li><A href="/captures">Captures</A> — record or upload audio, get the text, fix it, then use the clip as a voice or send the text to the Studio.</li>
          <li><A href="/assistant">Assistant</A> — ask questions about the app in English or Roman Urdu; it answers from the documentation.</li>
          <li><A href="/history">History</A> and every result — <K>Export options</K> gives MP3, FLAC and other formats, sample rate, loudness normalising, effects presets, an 8-second preview and a zip bundle with subtitles.</li>
        </Bullets>
      </>,
    },
    mcp: {
      title: "Connect AI assistants (MCP)",
      body: <>
        <p>Claude, Codex, Cursor and local models can use this app as a tool — for example “say this in Ali’s voice”. The backend must be running first.</p>
        <p>Open <A href="/settings">Settings</A> → <K>Connect an AI assistant (MCP)</K> and copy the snippet for your tool. In <K>Agent voice bindings</K> you can choose which voice each assistant speaks with.</p>
      </>,
    },
    trouble: {
      title: "Troubleshooting",
      body: <>
        <dl className="space-y-4">
          <div><dt className="font-semibold">The pill says “Not connected”</dt>
            <dd className="mt-1 text-text/80">The backend isn’t running or the address is wrong. On Colab: check the notebook is still running and open its newest <C>#api=…</C> link. On your PC: make sure the backend window (<C>start-windows.bat</C>, <C>./start-mac-linux.sh</C> or <C>python -m voice_cloner api</C>) is still open, then reload. Check <A href="/settings">Settings</A> → <K>Backend address</K>.</dd></div>
          <div><dt className="font-semibold">Browser blocks the connection (CORS / local network)</dt>
            <dd className="mt-1 text-text/80">When the browser asks to allow access to devices on your local network, choose <K>Allow</K>. If you clicked Block, allow it again from the lock icon next to the address bar (site settings). Brave and some privacy extensions block local addresses — try Chrome or Edge, or use <C>python -m voice_cloner up</C> and its link.</dd></div>
          <div><dt className="font-semibold">“The API rejected the request” / “Key needed” / 401</dt>
            <dd className="mt-1 text-text/80">The backend always asks for its key. Open the newest connect link it printed (the launchers open it for you), or paste the key in <A href="/settings">Settings</A> → <K>API key</K>. After <C>--new-key</C>, old links and saved keys stop working — open the new link.</dd></div>
          <div><dt className="font-semibold">“Too many wrong keys — wait 5 minutes” / 429</dt>
            <dd className="mt-1 text-text/80">After 10 wrong keys in 5 minutes the backend refuses this browser for 5 minutes. Wait, then open the correct connect link or fix the key in <A href="/settings">Settings</A>.</dd></div>
          <div><dt className="font-semibold">Colab disconnected</dt>
            <dd className="mt-1 text-text/80">Free Colab stops after idle time or a few hours. Run <K>Runtime</K> → <K>Run all</K> again and open the new link — the address changes each time. If you allowed Google Drive, your voices are still there; otherwise they were lost with the session, so keep a copy of important voices with <K>Export profile</K>.</dd></div>
          <div><dt className="font-semibold">Out of GPU memory (CUDA out of memory)</dt>
            <dd className="mt-1 text-text/80">Wait for other jobs to finish, use <strong>Draft</strong> or <strong>Final</strong> instead of Max, or split very long scripts. When training, lower <strong>Batch size</strong> in Advanced training settings. Restarting the backend frees memory.</dd></div>
          <div><dt className="font-semibold">“No GPU detected”</dt>
            <dd className="mt-1 text-text/80">On Colab you skipped the runtime step: <K>Runtime</K> → <K>Change runtime type</K> → <K>T4 GPU</K>, then run again.</dd></div>
          <div><dt className="font-semibold">The voice doesn’t sound like the person</dt>
            <dd className="mt-1 text-text/80">Use a cleaner reference: one speaker, no music, no echo, 10–30 seconds. Type the exact transcript. Pick the same <K>Language</K> as your text. Try <strong>Max</strong> quality, and re-record the 🔴 sentences. For the best match, fine-tune with 15+ minutes of audio.</dd></div>
          <div><dt className="font-semibold">Words are mispronounced</dt>
            <dd className="mt-1 text-text/80">Add a rule in <A href="/settings">Settings</A> → <K>Pronunciation rules</K>, for example <C>Claude = کلاڈ</C>. Write numbers and English names the way they should be spoken.</dd></div>
        </dl>
        <p>More help: the <A href="/assistant">Assistant</A> page, or the <A href={DOCS_URL}>documentation on GitHub</A>.</p>
      </>,
    },
    privacy: {
      title: "Privacy and consent",
      body: <>
        <Warn>Only clone voices you have permission to use — your own, or someone who has clearly agreed. Never use a cloned voice to trick, impersonate or harm anyone, and label AI-generated audio when you share it.</Warn>
        <p>Your recordings and generated audio are processed on the backend you started (your PC or your Colab session), not on this website. This site stores only your settings, the backend address and its key in your browser.</p>
      </>,
    },
    safety: {
      title: "Staying safe",
      body: <>
        <Bullets>
          <li><strong>Your backend runs only on your computer</strong> (or your own Colab session). The studio website never receives your audio — it goes straight from your browser to your own backend.</li>
          <li><strong>The key is the password to your backend.</strong> The connect link carries a one-time pairing code that the studio trades for the key (links from older versions carry the key itself), so don’t share or post it. The studio always asks before connecting to a new address: only press <K>Connect</K> for a backend you just started yourself — never for a link someone sent you. To use another device, use <A href="/settings">Settings</A> → <K>Pair another device</K>. If the key leaks, make a new one and open the new link it prints:</li>
        </Bullets>
        <Cmd label="make a new key" code="python -m voice_cloner api --new-key" />
        <Bullets>
          <li>Don’t start the backend with <C>--host 0.0.0.0</C> or <C>--no-key</C> unless you know why: the first opens it to every device on your network, the second turns the password off.</li>
          <li>Colab and <C>python -m voice_cloner up</C> links are public addresses: anyone who has the link can use your GPU and your voices. Keep them to yourself and stop the backend when you are done.</li>
          <li><strong>Consent:</strong> only clone your own voice or one you have clear permission for. The studio asks you to confirm this every time you add a voice; never use a voice to impersonate, defraud or mislead anyone.</li>
          <li><strong>AI disclosure:</strong> audio made here is labelled as AI-generated inside the file. Say so when you share it.</li>
        </Bullets>
      </>,
    },
};
export type GuideDict = typeof guideEn;

export const guideUr: GuideDict = {
  what: {
    title: "یہ کیا ہے اور آپ کو کیا چاہیے",
    body: <>
      <p>وائس کلونر ایک چھوٹی سی ریکارڈنگ سے کسی کی آواز سیکھ لیتا ہے اور پھر کوئی بھی اردو یا انگریزی تحریر اسی آواز میں بولتا ہے۔ یہ اپنا بنایا ہوا ہر جملہ خود جانچتا ہے اور کمزور جملے دوبارہ بناتا ہے۔</p>
      <p>یہ ویب سائٹ صرف <strong>اسٹوڈیو</strong> ہے (بٹن اور پلیئر)۔ اصل آواز بنانے والا انجن — یعنی <strong>بیک اینڈ (سرور)</strong> — گرافکس کارڈ (GPU) پر چلتا ہے۔ اسے آپ خود شروع کرتے ہیں اور یہ صفحہ اس سے جڑ جاتا ہے۔ آپ کی آڈیو اسی مشین پر رہتی ہے۔</p>
      <Bullets>
        <li><strong>سب سے آسان:</strong> مفت Google Colab — براؤزر کے اندر GPU۔ صرف Google اکاؤنٹ چاہیے۔</li>
        <li><strong>یا:</strong> آپ کا اپنا Windows/Linux کمپیوٹر جس میں NVIDIA گرافکس کارڈ ہو (تقریباً 8 GB ویڈیو میموری یا زیادہ آرام دہ ہے) اور Python 3.10 یا نیا۔</li>
        <li>جس آواز کو کلون کرنا ہے اس کی صاف ریکارڈنگ (10 سے 30 سیکنڈ)، اور اس شخص کی اجازت (دیکھیں <A href="#privacy">رازداری اور اجازت</A>)۔</li>
      </Bullets>
    </>,
  },
  start: {
    title: "بیک اینڈ شروع کریں",
    body: <>
      <H3 first>پہلا طریقہ — Google Colab (مفت، تجویز کردہ)</H3>
      <ColabButton href={COLAB_URL}>Google Colab میں کھولیں</ColabButton>
      <Steps>
        <li>اوپر <K>Google Colab میں کھولیں</K> پر کلک کریں اور اپنے Google اکاؤنٹ سے سائن ان کریں۔</li>
        <li>مینو میں <K>Runtime</K> ← <K>Change runtime type</K> ← <K>T4 GPU</K> چنیں ← <K>Save</K>۔</li>
        <li><K>Runtime</K> ← <K>Run all</K> چنیں۔ اگر Colab کہے کہ یہ نوٹ بک Google کی نہیں تو <K>Run anyway</K> دبائیں۔</li>
        <li>جب پوچھا جائے تو <strong>Google Drive</strong> کی اجازت دیں — آپ کی آوازیں، اڈاپٹر اور آڈیو <C>MyDrive/VoiceCloner</C> میں محفوظ رہتے ہیں تاکہ اگلی بار بھی ملیں۔ اگر انسٹال کے بعد Colab سیشن ری اسٹارٹ کرنے کو کہے تو ری اسٹارٹ کریں اور دوبارہ <K>Run all</K> چنیں۔</li>
        <li>انتظار کریں۔ پہلی بار سب کچھ انسٹال ہوتا ہے اور ماڈل ڈاؤن لوڈ ہوتے ہیں (تقریباً 5 سے 10 منٹ)۔ ٹیب کھلا رکھیں۔</li>
        <li>ایک لنک آئے گا جس کے آخر میں <C>#api=…</C> ہو گا۔ اس پر کلک کریں۔ یہ اسٹوڈیو کھلے گا اور پتے کی تصدیق مانگے گا — دیکھیں کہ یہ وہی لنک ہے جو آپ نے ابھی شروع کیا، پھر <K>جوڑیں</K> دبائیں۔ اوپر کا نشان <K>کنکٹڈ</K> ہو جائے گا۔</li>
      </Steps>
      <Tip>مفت Colab کچھ دیر استعمال نہ ہونے پر بند ہو جاتا ہے، اور ہر بار شروع کرنے پر لنک بدل جاتا ہے۔ اگر اسٹوڈیو «کنکشن نہیں» دکھائے تو نوٹ بک دوبارہ چلائیں اور نیا لنک کھولیں۔</Tip>
      <p className="text-xs text-mute">اس کی جگہ <C>gradio.live</C> والا لنک آ رہا ہے؟ تو سیل 3 میں <C>MODE = &quot;gradio&quot;</C> لکھا ہے، جو پرانی سب-ایک-ساتھ ایپ چلاتا ہے۔ اسے واپس <C>MODE = &quot;studio&quot;</C> کریں اور سیل 3 دوبارہ چلائیں، <C>#api=…</C> والا لنک مل جائے گا۔</p>

      <H3>دوسرا طریقہ — اپنا کمپیوٹر</H3>
      <p>پہلے <A href="https://www.python.org/downloads/">Python</A> ‏3.10 یا نیا انسٹال کریں۔ پھر پروجیکٹ لیں: GitHub سے <A href={`${REPO_URL}/archive/refs/heads/main.zip`}>ZIP ڈاؤن لوڈ کریں</A> اور اسے کھول (unzip) لیں، یا اگر آپ کے پاس <A href="https://git-scm.com/downloads">Git</A> ہے تو:</p>
      <Cmd label="پروجیکٹ ڈاؤن لوڈ کریں" code={`git clone ${REPO_URL}\ncd voice-cloner`} />
      <Steps>
        <li><strong>Windows:</strong> پروجیکٹ کا فولڈر کھولیں اور <C>start-windows.bat</C> پر ڈبل کلک کریں۔</li>
        <li><strong>Mac / Linux:</strong> پروجیکٹ کے فولڈر میں ٹرمینل کھولیں اور <C>./start-mac-linux.sh</C> چلائیں۔</li>
        <li>پہلی بار سب کچھ انسٹال ہوتا ہے اور ماڈل ڈاؤن لوڈ ہوتے ہیں — اس میں کئی منٹ لگتے ہیں۔ ونڈو کھلی رہنے دیں۔</li>
        <li>تیار ہوتے ہی آپ کا براؤزر یہ اسٹوڈیو کنکٹ لنک کے ساتھ کھولے گا۔ پتے کی تصدیق والے خانے میں <K>جوڑیں</K> دبائیں — اوپر کا نشان <K>کنکٹڈ</K> ہو جائے گا۔</li>
      </Steps>
      <p>کمانڈز لکھنا پسند ہے؟ ایک بار انسٹال کریں، پھر بیک اینڈ شروع کریں؛ <C>--open</C> کنکٹ لنک کے ساتھ اسٹوڈیو خود کھول دیتا ہے:</p>
      <Cmd label="انسٹال کریں" code="pip install -r requirements.txt -r requirements-api.txt" />
      <Cmd label="بیک اینڈ شروع کریں" code="python -m voice_cloner api --open" />
      <p>جب تک اسٹوڈیو استعمال کر رہے ہیں وہ ونڈو کھلی رہنے دیں۔ براؤزر <strong>آپ کے لوکل نیٹ ورک کے آلات تک رسائی</strong> کی اجازت مانگ سکتا ہے — <K>Allow</K> چنیں؛ اسی طرح یہ ویب سائٹ آپ کے اپنے کمپیوٹر کے بیک اینڈ تک پہنچتی ہے۔</p>
      <p>اسٹوڈیو کسی اور آلے (فون یا دوسرا کمپیوٹر) سے استعمال کرنا ہے؟ تو اس کی جگہ یوں شروع کریں اور جو لنک آئے وہ کھولیں:</p>
      <Cmd label="شیئر ہونے والے لنک کے ساتھ شروع کریں" code="python -m voice_cloner up" />
      <p>آپ کسی بھی بیک اینڈ کا پتہ خود بھی <A href="/settings">سیٹنگز</A> ← <K>بیک اینڈ کا پتہ</K> میں ڈال سکتے ہیں۔</p>
    </>,
  },
  voice: {
    title: "آواز بنائیں",
    body: <>
      <Steps>
        <li><A href="/voices">آوازیں</A> کھولیں ← <K>نئی آواز شامل کریں</K>۔</li>
        <li>اسے <K>نام</K> دیں (مثلاً <C>ali</C>)، <K>کلپ کی زبان</K> چنیں، اور <K>ریکارڈنگ</K> شامل کریں۔</li>
        <li><K>کلپ میں کیا بولا گیا ہے</K> میں بالکل وہی الفاظ لکھیں جو بولے گئے ہیں۔ یہ اختیاری ہے، مگر اس سے درستگی واضح طور پر بڑھتی ہے۔</li>
        <li><K>آواز محفوظ کریں</K> دبائیں۔ اب یہ آواز ہر صفحے کی آوازوں کی فہرست میں آ جائے گی۔</li>
      </Steps>
      <Tip>بہترین ریکارڈنگ: ایک ہی شخص کی 10 سے 30 سیکنڈ کی آواز، خاموش کمرہ، نہ موسیقی نہ گونج، عام رفتار سے بولنا۔ خاموش کمرے میں فون کا وائس نوٹ بھی اچھا چلتا ہے۔ اگر پیچھے ہلکی سی بھنبھناہٹ ہو تو <K>محفوظ کرنے سے پہلے شور صاف کریں</K> آن رکھیں۔</Tip>
      <p>آپ <A href="/captures">ریکارڈنگز</A> میں ریکارڈ کی ہوئی کسی بھی چیز سے بھی آواز بنا سکتے ہیں (<K>آواز بنائیں</K>)، اور <K>پروفائل ایکسپورٹ کریں</K> / <K>آواز کا پروفائل امپورٹ کریں</K> سے آوازیں ایک کمپیوٹر سے دوسرے پر لے جا سکتے ہیں۔</p>
    </>,
  },
  generate: {
    title: "آواز بنائیں (تحریر سے بولی)",
    body: <>
      <Steps>
        <li><A href="/">اسٹوڈیو</A> کھولیں۔ اوپر سے <K>آواز</K> اور <K>زبان</K> چنیں۔</li>
        <li><K>اسکرپٹ</K> میں اپنی تحریر لکھیں یا پیسٹ کریں۔ خالی لائن سے نیا پیراگراف شروع ہوتا ہے۔ آپ <K>بول کر لکھوائیں</K> دبا کر بول بھی سکتے ہیں۔</li>
        <li><K>کوالٹی</K> چنیں: <strong>ڈرافٹ</strong> جلدی جانچنے کے لیے، <strong>فائنل</strong> ہر جملے کی 3 کوششیں کر کے سب سے اچھی رکھتا ہے، <strong>میکس</strong> 5 کوششیں کرتا ہے (سب سے سست، سب سے صاف)۔</li>
        <li>اختیاری: <K>انداز</K> چنیں (قدرتی، ریل کی آواز، پرسکون وضاحت، پرجوش) اور <K>رفتار</K> اور <K>وقفے</K> بدلیں۔</li>
        <li><K>آواز بنائیں</K> دبائیں۔ ہر جملے کو ایک رنگ ملتا ہے: 🟢 مضبوط، 🟡 درمیانہ، 🔴 کمزور۔</li>
      </Steps>
      <p><strong>ایک جملہ ٹھیک کرنا:</strong> کسی کمزور حصے پر کلک کریں (فہرست میں یا ویوفارم پر)، ضرورت ہو تو اس کی تحریر بدلیں، اور <K>حصہ N دوبارہ ریکارڈ کریں</K> دبائیں۔ صرف وہی جملہ دوبارہ بنے گا۔ <K>کمزور حصے خود ٹھیک کریں</K> آن رکھیں تاکہ کمزور جملے متبادل ماڈلز سے خود دوبارہ بنیں۔</p>
      <p>بہت سارے اسکرپٹ ہیں؟ <K>بیچ (کئی اسکرپٹ ← zip)</K> آن کریں اور اسکرپٹس کے بیچ ایسی لائن رکھیں جس میں صرف <C>---</C> ہو۔</p>
    </>,
  },
  multi: {
    title: "کئی آوازیں",
    body: <>
      <p><A href="/multi">کئی آوازیں</A> کھولیں۔ اس کے دو موڈ ہیں:</p>
      <Bullets>
        <li><strong>ایک ساتھ — ایک تحریر، کئی آوازیں:</strong> 2 سے 8 آوازوں پر نشان لگائیں، ایک تحریر لکھیں، اور ہر آواز اسے بولے گی۔ بہترین آواز چننے یا کورس بنانے کے لیے اچھا ہے۔ ملا ہوا ٹریک چاہیے تو <K>ایک ٹریک بھی بنائیں جس میں سب آوازیں ایک ساتھ بولیں</K> آن کریں۔</li>
        <li><strong>باری باری — مکالمہ / اسکرپٹ:</strong> ہر قطار ایک لائن ہے جس کا اپنا بولنے والا ہے، ترتیب سے بولی جاتی ہے — گفتگو، ڈرامے اور اشتہارات کے لیے۔ تیروں سے ترتیب بدلیں اور <K>لائنوں کے بیچ وقفہ</K> طے کریں۔</li>
      </Bullets>
      <p>قطاریں ہاتھ سے بھرنے کی بجائے <K>اسکرپٹ پیسٹ کریں</K> کھولیں اور اس انداز میں لائنیں پیسٹ کریں (کولن سے پہلے کا نام آپ کی کسی آواز کا نام ہونا چاہیے؛ چھوٹے بڑے حروف سے فرق نہیں پڑتا):</p>
      <Cmd label="مثال اسکرپٹ" code={"Ali: Assalam o alaikum, kaise hain aap?\nSara: Walaikum assalam, main theek hoon.\nAli: Aaj ka plan kya hai?"} />
      <p>جن لائنوں کا نام کسی آواز سے نہ ملے وہ دکھا دی جاتی ہیں تاکہ آپ انہیں ٹھیک کر سکیں۔ آپ کو پورا مکالمہ WAV/MP3 میں، سب ٹائٹلز (SRT)، ایک ٹیکسٹ فائل، اور ہر لائن الگ سے ملتی ہے۔</p>
    </>,
  },
  advanced: {
    title: "ایڈوانسڈ کلوننگ سیٹنگز",
    body: <>
      <p>اسٹوڈیو اور کئی آوازوں والے صفحے پر ایک بند حصہ <K>ایڈوانسڈ کلوننگ</K> ہے۔ عام استعمال میں اس کی ضرورت نہیں — <K>کوالٹی</K> کا انتخاب پہلے ہی اچھی ویلیوز رکھ دیتا ہے۔ اسے تبھی کھولیں جب نتیجہ عجیب لگے۔</p>
      <Bullets>
        <li><strong>خودکار</strong> کا مطلب ہے «کوالٹی پری سیٹ کے مطابق»۔ جب تک آپ کوئی سیٹنگ نہ بدلیں، اس کے لیے کچھ نہیں بھیجا جاتا۔</li>
        <li>ہر کنٹرول کے نیچے ایک لائن کی وضاحت ہے۔ ایک وقت میں ایک ہی چیز بدلیں، وہی چھوٹی تحریر دوبارہ بنائیں، اور موازنہ کریں۔</li>
        <li>آپ کی پسند اسی براؤزر میں محفوظ رہتی ہے۔ واپس جانے کے لیے <K>سب ڈیفالٹ پر واپس</K> دبائیں۔</li>
      </Bullets>
      <p>سیٹنگز کی اصل فہرست آپ کے بیک اینڈ سے آتی ہے، اس لیے نئے بیک اینڈ میں مزید آپشن ہو سکتے ہیں۔</p>
    </>,
  },
  finetune: {
    title: "فائن ٹیوننگ (اپنا اڈاپٹر ٹرین کریں)",
    body: <>
      <p>10 سے 30 سیکنڈ سے کلوننگ پہلے ہی چلتی ہے۔ فائن ٹیوننگ ماڈل کو ایک آواز زیادہ گہرائی سے سکھاتی ہے اور اس کے لیے کہیں زیادہ آڈیو چاہیے۔ <A href="/train">ٹریننگ</A> کھولیں:</p>
      <Steps>
        <li><strong>اپنی ریکارڈنگز تیار کریں:</strong> ایک ہی شخص کی 15 منٹ سے زیادہ صاف آواز اپ لوڈ کریں (30 سے 60 منٹ اور بہتر)۔ لمبی فائلیں خود کٹتی ہیں اور ان کی تحریر بنتی ہے۔</li>
        <li><strong>تحریریں چیک کریں:</strong> غلط الفاظ ٹھیک کریں — غلط تحریر غلط آوازیں سکھاتی ہے۔ نشان والے کلپ پہلے دکھائے جاتے ہیں۔ <K>درستیاں محفوظ کریں</K> دبائیں۔</li>
        <li><strong>فائن ٹیون:</strong> ڈیفالٹ ویلیوز اچھی ہیں۔ اندازاً: تقریباً 15 منٹ ڈیٹا کے لیے 800 اسٹیپس اور رینک 16، 20 سے 40 منٹ کے لیے 1500 اسٹیپس اور رینک 32، 40 منٹ سے زیادہ کے لیے 3000 اسٹیپس اور رینک 64۔ بٹن کے نیچے اندازاً وقت دکھایا جاتا ہے۔</li>
        <li><strong>بہترین چیک پوائنٹ چنیں:</strong> <K>چیک پوائنٹس کا موازنہ کریں</K> ہر محفوظ چیک پوائنٹ سے ٹیسٹ جملے بناتا ہے اور جیتنے والا رکھتا ہے۔ پھر اسٹوڈیو میں <K>فائن ٹیون اڈاپٹر</K> سے اڈاپٹر چنیں۔</li>
      </Steps>
      <p><K>ایڈوانسڈ ٹریننگ سیٹنگز</K> (ٹریننگ بٹن کے نیچے بند حصہ) میں LoRA alpha، ڈراپ آؤٹ، بیچ سائز، گریڈینٹ اکیومولیشن، وارم اپ اور چیک پوائنٹ کا وقفہ ہیں — ہر ایک کے ساتھ لکھا ہے کہ کب بدلنا ہے۔ عام مسئلہ: اگر «out of memory» آئے تو <strong>بیچ سائز</strong> کم کریں اور <strong>گریڈینٹ اکیومولیشن</strong> بڑھائیں۔</p>
      <p><A href="/compare">موازنہ</A> سے ایک ہی تحریر اڈاپٹر کے ساتھ اور بغیر، نمبروں سمیت ساتھ ساتھ سنیں۔</p>
    </>,
  },
  more: {
    title: "لائیو، ریکارڈنگز، مددگار اور ایکسپورٹ",
    body: <>
      <Bullets>
        <li><A href="/live">لائیو</A> — <K>تحریر ← آواز</K> پہلا جملہ تیار ہوتے ہی چلنا شروع کر دیتا ہے؛ <K>آپ کی بولی ← کلون آواز</K> سے آپ بولیں اور چنی ہوئی آواز میں واپس سنیں (ترجمے کے لیے انگریزی آؤٹ پٹ چنیں)۔</li>
        <li><A href="/captures">ریکارڈنگز</A> — آڈیو ریکارڈ یا اپ لوڈ کریں، اس کی تحریر لیں، ٹھیک کریں، پھر کلپ کو آواز بنائیں یا تحریر اسٹوڈیو میں بھیجیں۔</li>
        <li><A href="/assistant">مددگار</A> — ایپ کے بارے میں انگریزی یا رومن اردو میں سوال پوچھیں؛ یہ دستاویزات سے جواب دیتا ہے۔</li>
        <li><A href="/history">پچھلا کام</A> اور ہر نتیجہ — <K>ایکسپورٹ کے آپشن</K> میں MP3، FLAC اور دوسرے فارمیٹ، سیمپل ریٹ، آواز کی بلندی برابر کرنا، ایفیکٹ پری سیٹ، 8 سیکنڈ کی جھلک اور سب ٹائٹلز کے ساتھ zip بنڈل ہیں۔</li>
      </Bullets>
    </>,
  },
  mcp: {
    title: "AI مددگار جوڑیں (MCP)",
    body: <>
      <p>Claude، Codex، Cursor اور مقامی ماڈل اس ایپ کو ٹول کے طور پر استعمال کر سکتے ہیں — مثلاً «یہ علی کی آواز میں بولو»۔ پہلے بیک اینڈ چلنا چاہیے۔</p>
      <p><A href="/settings">سیٹنگز</A> ← <K>AI مددگار جوڑیں (MCP)</K> کھولیں اور اپنے ٹول کا ٹکڑا کاپی کریں۔ <K>ایجنٹ کی آوازیں</K> میں آپ طے کر سکتے ہیں کہ ہر مددگار کس آواز میں بولے۔</p>
    </>,
  },
  trouble: {
    title: "مسائل کا حل",
    body: <>
      <dl className="space-y-4">
        <div><dt className="font-semibold">اوپر «کنکشن نہیں» لکھا ہے</dt>
          <dd className="mt-1 text-text/80">بیک اینڈ نہیں چل رہا یا پتہ غلط ہے۔ Colab پر: دیکھیں نوٹ بک ابھی چل رہی ہے اور اس کا تازہ ترین <C>#api=…</C> لنک کھولیں۔ اپنے کمپیوٹر پر: یقینی بنائیں کہ بیک اینڈ والی ونڈو (<C>start-windows.bat</C>، <C>./start-mac-linux.sh</C> یا <C>python -m voice_cloner api</C>) ابھی کھلی ہے، پھر صفحہ دوبارہ لوڈ کریں۔ <A href="/settings">سیٹنگز</A> ← <K>بیک اینڈ کا پتہ</K> دیکھیں۔</dd></div>
        <div><dt className="font-semibold">براؤزر کنکشن روک رہا ہے (CORS / لوکل نیٹ ورک)</dt>
          <dd className="mt-1 text-text/80">جب براؤزر لوکل نیٹ ورک کے آلات تک رسائی کی اجازت مانگے تو <K>Allow</K> چنیں۔ اگر آپ نے Block دبا دیا تھا تو ایڈریس بار کے ساتھ تالے کے نشان (site settings) سے دوبارہ اجازت دیں۔ Brave اور کچھ پرائیویسی ایکسٹینشنز لوکل پتے روکتی ہیں — Chrome یا Edge آزمائیں، یا <C>python -m voice_cloner up</C> اور اس کا لنک استعمال کریں۔</dd></div>
        <div><dt className="font-semibold">«API نے درخواست رد کر دی» / «کلید (key) چاہیے» / 401</dt>
          <dd className="mt-1 text-text/80">بیک اینڈ ہمیشہ اپنی کلید مانگتا ہے۔ اس کا دکھایا ہوا تازہ ترین کنکٹ لنک کھولیں (لانچر اسے خود کھول دیتے ہیں)، یا کلید <A href="/settings">سیٹنگز</A> ← <K>API کلید</K> میں ڈالیں۔ <C>--new-key</C> کے بعد پرانے لنک اور محفوظ کلید کام نہیں کرتے — نیا لنک کھولیں۔</dd></div>
        <div><dt className="font-semibold">«بہت زیادہ غلط کلیدیں — 5 منٹ انتظار کریں» / 429</dt>
          <dd className="mt-1 text-text/80">5 منٹ میں 10 غلط کلیدوں کے بعد بیک اینڈ اس براؤزر کو 5 منٹ کے لیے روک دیتا ہے۔ انتظار کریں، پھر درست کنکٹ لنک کھولیں یا <A href="/settings">سیٹنگز</A> میں کلید ٹھیک کریں۔</dd></div>
        <div><dt className="font-semibold">Colab بند ہو گیا</dt>
          <dd className="mt-1 text-text/80">مفت Colab کچھ دیر خالی رہنے پر یا چند گھنٹوں بعد بند ہو جاتا ہے۔ <K>Runtime</K> ← <K>Run all</K> دوبارہ چلائیں اور نیا لنک کھولیں — پتہ ہر بار بدلتا ہے۔ اگر آپ نے Google Drive کی اجازت دی تھی تو آپ کی آوازیں وہیں ہیں؛ ورنہ وہ سیشن کے ساتھ ختم ہو گئیں، اس لیے اہم آوازوں کی کاپی <K>پروفائل ایکسپورٹ کریں</K> سے رکھیں۔</dd></div>
        <div><dt className="font-semibold">GPU کی میموری ختم (CUDA out of memory)</dt>
          <dd className="mt-1 text-text/80">دوسرے کام ختم ہونے دیں، میکس کی بجائے <strong>ڈرافٹ</strong> یا <strong>فائنل</strong> استعمال کریں، یا بہت لمبے اسکرپٹ کو حصوں میں بانٹیں۔ ٹریننگ میں ایڈوانسڈ ٹریننگ سیٹنگز سے <strong>بیچ سائز</strong> کم کریں۔ بیک اینڈ ری اسٹارٹ کرنے سے میموری خالی ہو جاتی ہے۔</dd></div>
        <div><dt className="font-semibold">«کوئی GPU نہیں ملا»</dt>
          <dd className="mt-1 text-text/80">Colab پر آپ نے رن ٹائم والا قدم چھوڑ دیا: <K>Runtime</K> ← <K>Change runtime type</K> ← <K>T4 GPU</K>، پھر دوبارہ چلائیں۔</dd></div>
        <div><dt className="font-semibold">آواز اس شخص جیسی نہیں لگتی</dt>
          <dd className="mt-1 text-text/80">زیادہ صاف حوالہ آواز استعمال کریں: ایک ہی شخص، نہ موسیقی نہ گونج، 10 سے 30 سیکنڈ۔ بالکل درست تحریر لکھیں۔ وہی <K>زبان</K> چنیں جو آپ کی تحریر کی ہے۔ <strong>میکس</strong> کوالٹی آزمائیں، اور 🔴 جملے دوبارہ ریکارڈ کریں۔ سب سے اچھی مطابقت کے لیے 15 منٹ سے زیادہ آڈیو سے فائن ٹیون کریں۔</dd></div>
        <div><dt className="font-semibold">الفاظ غلط بولے جا رہے ہیں</dt>
          <dd className="mt-1 text-text/80"><A href="/settings">سیٹنگز</A> ← <K>تلفظ کے اصول</K> میں اصول شامل کریں، مثلاً <bdi className="rounded bg-raise px-1">Claude = کلاڈ</bdi>۔ نمبر اور انگریزی نام ویسے لکھیں جیسے بولے جانے چاہئیں۔</dd></div>
      </dl>
      <p>مزید مدد: <A href="/assistant">مددگار</A> کا صفحہ، یا <A href={DOCS_URL}>GitHub پر دستاویزات</A>۔</p>
    </>,
  },
  privacy: {
    title: "رازداری اور اجازت",
    body: <>
      <Warn>صرف وہی آوازیں کلون کریں جن کی آپ کو اجازت ہو — اپنی، یا اس شخص کی جس نے صاف طور پر رضامندی دی ہو۔ کلون آواز کو کبھی کسی کو دھوکا دینے، کسی کا روپ دھارنے یا نقصان پہنچانے کے لیے استعمال نہ کریں، اور شیئر کرتے وقت بتائیں کہ آواز AI سے بنی ہے۔</Warn>
      <p>آپ کی ریکارڈنگز اور بنی ہوئی آڈیو اسی بیک اینڈ پر پروسیس ہوتی ہیں جو آپ نے شروع کیا (آپ کا کمپیوٹر یا آپ کا Colab سیشن)، اس ویب سائٹ پر نہیں۔ یہ سائٹ آپ کے براؤزر میں صرف آپ کی سیٹنگز، بیک اینڈ کا پتہ اور اس کی کلید رکھتی ہے۔</p>
    </>,
  },
  safety: {
    title: "محفوظ رہیں",
    body: <>
      <Bullets>
        <li><strong>آپ کا بیک اینڈ صرف آپ کے کمپیوٹر پر چلتا ہے</strong> (یا آپ کے اپنے Colab سیشن میں)۔ اسٹوڈیو کی ویب سائٹ کو آپ کی آڈیو کبھی نہیں ملتی — وہ سیدھی آپ کے براؤزر سے آپ کے اپنے بیک اینڈ تک جاتی ہے۔</li>
        <li><strong>کلید آپ کے بیک اینڈ کا پاس ورڈ ہے۔</strong> کنکٹ لنک میں ایک بار چلنے والا pairing کوڈ ہوتا ہے جس کے بدلے اسٹوڈیو کلید لیتا ہے (پرانے ورژن کے لنک میں خود کلید ہوتی ہے)، اس لیے لنک کسی کو نہ بھیجیں اور نہ کہیں پوسٹ کریں۔ نئے پتے سے جڑنے سے پہلے اسٹوڈیو ہمیشہ پوچھتا ہے: <K>جوڑیں</K> صرف اسی بیک اینڈ کے لیے دبائیں جو آپ نے ابھی خود شروع کیا ہو — کسی کے بھیجے ہوئے لنک کے لیے کبھی نہیں۔ دوسرا آلہ جوڑنے کے لیے <A href="/settings">سیٹنگز</A> ← <K>دوسرا آلہ جوڑیں</K> استعمال کریں۔ اگر کلید لیک ہو جائے تو نئی بنائیں اور جو نیا لنک آئے وہ کھولیں:</li>
      </Bullets>
      <Cmd label="نئی کلید بنائیں" code="python -m voice_cloner api --new-key" />
      <Bullets>
        <li>جب تک وجہ معلوم نہ ہو، بیک اینڈ کو <C>--host 0.0.0.0</C> یا <C>--no-key</C> کے ساتھ شروع نہ کریں: پہلا اسے آپ کے نیٹ ورک کے ہر آلے کے لیے کھول دیتا ہے، دوسرا پاس ورڈ بند کر دیتا ہے۔</li>
        <li>Colab اور <C>python -m voice_cloner up</C> کے لنک عوامی پتے ہیں: جس کے پاس بھی لنک ہو وہ آپ کا GPU اور آپ کی آوازیں استعمال کر سکتا ہے۔ انہیں اپنے تک رکھیں اور کام ختم ہونے پر بیک اینڈ بند کر دیں۔</li>
        <li><strong>اجازت:</strong> صرف اپنی آواز کلون کریں یا وہ جس کی آپ کو صاف اجازت ہو۔ ہر نئی آواز شامل کرتے وقت اسٹوڈیو آپ سے اس کی تصدیق مانگتا ہے؛ کسی آواز کو کبھی کسی کا روپ دھارنے، فراڈ یا گمراہ کرنے کے لیے استعمال نہ کریں۔</li>
        <li><strong>AI کی وضاحت:</strong> یہاں بنی آڈیو فائل کے اندر AI سے بنی ہوئی کا لیبل لگا ہوتا ہے۔ شیئر کرتے وقت بتا دیں کہ یہ AI آواز ہے۔</li>
      </Bullets>
    </>,
  },
};
