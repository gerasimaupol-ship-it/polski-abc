# Polski ABC — notes for coding agents (Codex)

## Who this is for
- The user is a parent building this app. Target learner: a **7-year-old Russian-speaking child** in a Polish school.
- The child learns from **Russian**, uses a **phone** (iPhone, sometimes Android), and **reads Russian poorly**, so the app is **voice-first**: every task is spoken aloud, text on screen is short and large.
- **Talk to the user in Russian.** Keep explanations plain, non-technical, and say what you verified and what you could not (for example, you cannot hear the audio).
- The user tests on a real phone and reports by ear ("this syllable sounds wrong"). Ask which phrase, then fix only that phrase.

## What it is
- A PWA hosted on **GitHub Pages**: https://gerasimaupol-ship-it.github.io/polski-abc/ (repo `gerasimaupol-ship-it/polski-abc`, branch `main`).
- Pushing to `main` publishes the site (about 1 minute). The link is shared with other parents, so **the repo is public**: never commit secrets or personal data.
- No build step, no framework, no dependencies in the app itself.

## Files
| Path | What |
|---|---|
| `index.html` | The whole app: CSS, a data `<script>` (lessons + all phrase texts + `allPhrases()`), and an app `<script>` (audio, screens, lesson steps). ~1700 lines. |
| `sw.js` | Service worker: offline cache of the app and **all** recordings. Constant `CACHE = 'polski-abc-vNN'`. |
| `manifest.json`, `icon-*.png`, `apple-touch-icon.png` | PWA install. |
| `audio/` | Pre-recorded voice: `*.mp3` + `index.json` mapping `"lang|text"` → file name. Committed. |
| `audio_src/` | Raw ElevenLabs takes before processing (gitignored, local only). Lets loudness/speed change without paying for new TTS. |
| `tools/build_audio.py` | Generates missing recordings via ElevenLabs and processes them with ffmpeg. |
| `Инструкция для родителей.txt`, `Пробы голосов/` | Local only (gitignored): parent instructions and voice samples the user listened to. |

## Golden rules
1. **Bump `CACHE` in `sw.js` on every deploy** (`polski-abc-v34` → `v35` …). Otherwise phones keep the old version.
2. **Every spoken phrase must have a recording.** After adding or changing any text that is spoken, run `python3 tools/build_audio.py --dry-run`, then `python3 tools/build_audio.py`, and commit `audio/` together with `index.html`. The dry run must end with `озвучить: 0`.
3. **Never print, paste, or commit the ElevenLabs API key.** It lives only in `~/.elevenlabs_key` (chmod 600). The script reads it itself.
4. ElevenLabs is a paid plan (Starter, ~30 000 characters/month; about 17 000 used by 2026-12-10). Say roughly how many characters a change will cost; don't regenerate everything without asking.
5. Don't change voices, models, loudness, or speed without the user's request: each was chosen by the user by ear.
6. Commit messages in English; push to `main` only when the work is done and verified.

## How speech works
- `say([[lang, text], ...])` plays phrases in order and **returns a Promise** that resolves when playback finishes. `lang` is `'ru'` or `'pl'`.
- Playback: Web Audio API (`AudioContext` + decoded mp3 from `audio/index.json`). If a recording is missing or fails, it falls back to `speechSynthesis` (bad quality; avoid).
- iPhone quirks (hard-won, keep them): `navigator.audioSession.type = 'playback'`; the audio context is **recreated on the first tap after the page was hidden** (`ctxStale` set on `visibilitychange`/`pagehide`/`freeze`), plus kicks on `touchend`/`click`.
- `afterSpeech(promise, node, fn)` advances to the next step only after the praise finished (min 0.9 s, max 7 s) and only if the node is still on screen.

### Phrase tables (in the data script)
- `P` — Russian prompts; `P_PL` — the same prompts in Polish. `both(key)` → Russian, then Polish.
- Pattern used everywhere: the task is spoken in Russian, then repeated in Polish. Exception: tasks "choose the Russian letter/sound" are Russian only.
- Praise after a correct answer is **Polish only** (`PRAISE` pairs `[pl, ru]`); a card shows the Polish word with the Russian translation underneath. "Try again" alternates RU/PL (`again()`).
- `allPhrases()` lists **everything** that can be spoken; `build_audio.py` runs it with `node` to know what to record. If you add a new kind of spoken text, add it to `allPhrases()`.

### Voices and processing (`tools/build_audio.py`)
- Russian: voice **Rina** `ycbyWsnf4hqZgdpKHqiU`, model `eleven_flash_v2_5` with `language_code: ru` (fixes the accent: «супер», not «супэр»).
- Polish: voice **Asia** `Bz1e1clEKwgN71Vx7cxj`, model `eleven_multilingual_v2`.
- `OVERRIDES`: single phrases the default Polish model mispronounces are recorded with `eleven_flash_v2_5` + `pl` (currently `ce… cebula`, `ry… ryba`). When the user reports a wrong Polish pronunciation: make 3–5 sample variants into `Пробы голосов/<name>/`, let the user choose by ear, then add an override.
- ffmpeg chain: cut long pauses to ~0.25 s → (Russian) `atempo=1.1` → compressor → loudness to target (RU −16 LUFS, PL −14 LUFS) → limiter.
- File name = `sha1(lang|normTag|modelTag|text)[:12].mp3`. Changing processing means changing the tag in `NORM` so phones download new files. Raw takes in `audio_src/` are reused, so re-processing is free.
- Requires: `python3`, `node`, `ffmpeg`/`ffprobe`.

## App structure
- Start screen → home with stage cards → stage screen with lessons → lesson (steps with a progress bar) → done screen (stars).
- **Stage 1 «Буквы»** — 32 letters in groups (`RAW` → `LETTERS`, `GROUPS`). Steps: intro, hear, read (Russian sound), case, handwritten (lo/up), trace upper, trace lower.
- **Stage 2 «Звуки из двух букв»** — 12 digraphs: sz, cz, ch, rz, dz, dż, dź, ci, si, zi, ni, dzi (`DRAW` → `UNITS`, `DGROUPS`, `kind:'dg'`).
- **Stage 3 «Слоги»** — 6 lessons × 6 syllables (`SRAW` → `SYLL`, `kind:'sy'`). Audio is «syllable… word» (`ma… mama`), the user's choice.
- **Stage 4 «Числа»** — numbers 0–100 in 4 lessons (`NRAW` → `NUMS`, `kind:'nm'`, `numWord(n)`): 0–10, 11–20, tens, 21–99. Tasks: hear, read, count (0–10), build tens+units (21–99).
- **Stage 5 «Ситуации»** — everyday scenes (`TRAW` → `SITS`, `kind:'st'`, characters in `WHO`): Знакомство, В классе, В столовой. Lesson: new words (picture + PL + RU) → comic-style scene (lines auto-play; tapping a line shows and speaks the Russian translation) → tasks mixed: hear word → picture, read word → picture, «Что ты скажешь?» (situation in Russian, choose the Polish phrase; 🔊 next to each answer plays it), fill the missing word → plus 2 review tasks from earlier situations. Wrong answers are counted in `prog.miss` (`w:<word>`, `a:<phrase>`) and come back first in review. Planned next: На перемене, В магазине, Мне плохо; later home/family, weather/clothes. Avoid gendered Russian verbs in prompts («ты пришёл/пришла»).
- Every lesson's first page: the **«Dalej / Дальше»** button is faded until the child has tapped and heard every word/syllable/number on the page (`listenGate`), then turns green.
- Every step has a «🔁 Повторить» button.
- Tracing (`stepTrace`): canvas masks; passes **only on the «Готово» button**, never automatically. Thresholds `PASS_*` (lenient) and `READY_*` (stricter, makes the button pulse). Coverage uses a widened hit stroke (`HIT_W`) so the child doesn't have to fill the whole line width. The user found stricter settings annoying — don't tighten.
- **Challenge (optional)**: daily streak 🔥, star wallet ⭐, freezes 🧊 (buy for stars, cover a missed day), name and boy/girl. Off by default; enabled from the «🔥 Челлендж» button on home.
- Progress is stored in `localStorage` key `polski-abc-v1` (stars per lesson key, days, wallet, freezes, name, sex, challenge flag). Keep backward compatibility with existing data on the child's phone.
- Install help screen: iPhone (Safari → Share → Add to Home Screen) and Android (Chrome; one-tap button via `beforeinstallprompt`), copy-link button, sound check.

## Testing
- Serve locally from the project folder: `python3 -m http.server 8791`, open http://localhost:8791 at phone size (375×812).
- Walk the changed lesson end to end. Check that no spoken phrase is missing from `audio/index.json` (a dry run of the build script showing `озвучить: 0` covers this).
- After pushing, check the live site serves the new `sw.js` version.
- Tell the user to update the installed app: close it completely and reopen, twice.

## Roadmap (agreed with the user)
Done: alphabet → digraphs → syllables → numbers to 100 → situations (first 3).
Next ideas: first words with pictures (stress on the penultimate syllable can be highlighted), themed vocabulary (school, family, colours, food, animals, body, clothes), everyday school phrases (*Dzień dobry*, *Nie rozumiem*, *Mogę wyjść do toalety?*), short sentences and mini-stories, a "review my mistakes" lesson, hundreds/thousands and a number constructor (test how stitched audio sounds first).
The app name stays **Polski ABC** (user's decision).
