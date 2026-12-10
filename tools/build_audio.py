#!/usr/bin/env python3
"""Озвучивает все фразы приложения через ElevenLabs и кладёт их в audio/.

Фразы берутся из index.html (функция allPhrases). Уже озвученные фразы
не трогаются: после правки текста озвучиваются только новые.

Запуск:  python3 tools/build_audio.py           — озвучить недостающие
         python3 tools/build_audio.py --dry-run — только посчитать
Ключ читается из ~/.elevenlabs_key.
"""
import hashlib, json, os, re, subprocess, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO = os.path.join(ROOT, 'audio')
VOICES = {
    'ru': 'ycbyWsnf4hqZgdpKHqiU',  # Rina — тёплый, выразительный (русский)
    'pl': 'Bz1e1clEKwgN71Vx7cxj',  # Asia — тёплый, дружелюбный (польский)
}
# Модель для каждого языка. Русский: flash v2.5 с явным языком — без акцента («супер», а не «супэр»).
MODELS = {
    'ru': ('eleven_flash_v2_5', 'ru'),
    'pl': ('eleven_multilingual_v2', None),
}
FORMAT = 'mp3_44100_64'
SETTINGS = {'stability': 0.6, 'similarity_boost': 0.8}


def phrases():
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    data = next(s for s in re.findall(r'<script>(.*?)</script>', html, re.S) if 'const RAW' in s)
    js = data + '\nprocess.stdout.write(JSON.stringify(allPhrases()));'
    out = subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout
    seen, res = set(), []
    for lang, text in json.loads(out):
        if (lang, text) not in seen:
            seen.add((lang, text)); res.append((lang, text))
    return res


# Все записи выравниваются по громкости, чтобы польский и русский звучали одинаково.
TARGET_LUFS = -16.0
PEAK_DB = -1.5
NORM_TAG = 'n1|'


def fname(lang, text, norm=True):
    # Имя файла зависит от модели и выравнивания: при их смене файлы получают новые имена,
    # и телефоны не берут старые записи из кэша.
    model = MODELS[lang][0]
    tag = '' if model == 'eleven_multilingual_v2' else model + '|'
    if norm:
        tag = NORM_TAG + tag
    return hashlib.sha1(f'{lang}|{tag}{text}'.encode()).hexdigest()[:12] + '.mp3'


def measure(path):
    o = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], capture_output=True, text=True).stderr
    return float(re.findall(r'I:\s+(-?[\d.]+) LUFS', o)[-1]), float(re.findall(r'Peak:\s+(-?[\d.]+) dBFS', o)[-1])


def normalize(src, dst):
    """Громкость к TARGET_LUFS; если пики упираются в потолок — мягкий лимитер."""
    lufs, peak = measure(src)
    gain = TARGET_LUFS - lufs
    af = f'volume={gain:.2f}dB'
    if peak + gain > PEAK_DB:
        af += f',alimiter=limit={10 ** (PEAK_DB / 20):.3f}:level=false'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-af', af,
                    '-ar', '44100', '-ac', '1', '-c:a', 'libmp3lame', '-b:a', '64k', dst], check=True)


def tts(key, lang, text, path):
    model, code = MODELS[lang]
    b = {'text': text, 'model_id': model, 'voice_settings': SETTINGS}
    if code:
        b['language_code'] = code
    body = json.dumps(b).encode()
    req = urllib.request.Request(
        f'https://api.elevenlabs.io/v1/text-to-speech/{VOICES[lang]}?output_format={FORMAT}',
        data=body, headers={'xi-api-key': key, 'Content-Type': 'application/json'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                open(path, 'wb').write(r.read())
            return
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors='replace')[:300]
            if e.code == 429 and attempt < 3:
                time.sleep(3 * (attempt + 1)); continue
            raise SystemExit(f'Ошибка ElevenLabs {e.code}: {msg}')


def main():
    dry = '--dry-run' in sys.argv
    os.makedirs(AUDIO, exist_ok=True)
    items = phrases()
    index = {f'{l}|{t}': fname(l, t) for l, t in items}
    todo = [(l, t) for l, t in items if not os.path.exists(os.path.join(AUDIO, fname(l, t)))]
    chars = sum(len(t) for l, t in todo if not os.path.exists(os.path.join(AUDIO, fname(l, t, norm=False))))
    print(f'Фраз всего: {len(items)}, озвучить: {len(todo)}, символов: {chars}')
    if dry:
        return
    key = None
    for i, (l, t) in enumerate(todo, 1):
        dst = os.path.join(AUDIO, fname(l, t))
        old = os.path.join(AUDIO, fname(l, t, norm=False))
        if os.path.exists(old):  # уже озвучено до выравнивания — только выравниваем
            normalize(old, dst)
            print(f'  {i}/{len(todo)} выровнено [{l}] {t}')
            continue
        key = key or open(os.path.expanduser('~/.elevenlabs_key')).read().strip()
        raw = dst + '.raw.mp3'
        tts(key, l, t, raw)
        normalize(raw, dst)
        os.remove(raw)
        print(f'  {i}/{len(todo)} [{l}] {t}')
    # удалить записи фраз, которых больше нет
    keep = set(index.values())
    for f in os.listdir(AUDIO):
        if f.endswith('.mp3') and f not in keep:
            os.remove(os.path.join(AUDIO, f)); print('  удалено:', f)
    with open(os.path.join(AUDIO, 'index.json'), 'w', encoding='utf-8') as fh:
        json.dump(index, fh, ensure_ascii=False, indent=0)
    print('Готово.')


if __name__ == '__main__':
    main()
