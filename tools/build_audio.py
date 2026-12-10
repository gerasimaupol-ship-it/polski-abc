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
# Исходные записи ElevenLabs (без обработки). Хранятся локально, чтобы менять громкость без новой озвучки.
SRC = os.path.join(ROOT, 'audio_src')
VOICES = {
    'ru': 'ycbyWsnf4hqZgdpKHqiU',  # Rina — тёплый, выразительный (русский)
    'pl': 'Bz1e1clEKwgN71Vx7cxj',  # Asia — тёплый, дружелюбный (польский)
}
# Модель для каждого языка. Русский: flash v2.5 с явным языком — без акцента («супер», а не «супэр»).
MODELS = {
    'ru': ('eleven_flash_v2_5', 'ru'),
    'pl': ('eleven_multilingual_v2', None),
}
# Отдельные фразы, которые обычная модель произносит неправильно (например, «ce» как «че»).
# Для них — модель с явным языком. Выбрано родителем по пробам.
OVERRIDES = {
    ('pl', 'ce… cebula'): ('eleven_flash_v2_5', 'pl'),
    ('pl', 'ry… ryba'): ('eleven_flash_v2_5', 'pl'),
}


def model_for(lang, text):
    return OVERRIDES.get((lang, text), MODELS[lang])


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


# Все записи выравниваются по громкости. Польский чуть громче русского (по просьбе родителя).
# При смене громкости меняйте и метку: файлы получат новые имена, и телефоны скачают их заново.
NORM = {
    # (метка, громкость LUFS, скорость речи)
    'ru': ('n7|', -16.0, 1.1),   # русский на 10% быстрее (по просьбе родителя)
    'pl': ('n5|', -14.0, 1.0),
}
# Прежние варианты файлов с исходной скоростью, из которых можно пересчитать без новой озвучки
OLD_TAGS = ['n6|', 'n1|', '']
PEAK_DB = -1.5


def fname(lang, text, tag=None):
    # Имя файла зависит от модели и громкости: при их смене файлы получают новые имена,
    # и телефоны не берут старые записи из кэша.
    model = model_for(lang, text)[0]
    mtag = '' if model == 'eleven_multilingual_v2' else model + '|'
    if tag is None:
        tag = NORM[lang][0]
    return hashlib.sha1(f'{lang}|{tag}{mtag}{text}'.encode()).hexdigest()[:12] + '.mp3'


def src_path(lang, text):
    return os.path.join(SRC, fname(lang, text, 'src|'))


def existing_source(lang, text):
    """Исходник фразы или уже озвученный файл с другой громкостью (если есть)."""
    if os.path.exists(src_path(lang, text)):
        return src_path(lang, text)
    for tag in OLD_TAGS:
        if tag != NORM[lang][0]:
            f = os.path.join(AUDIO, fname(lang, text, tag))
            if os.path.exists(f):
                return f
    return None


def measure(path):
    o = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], capture_output=True, text=True).stderr
    return float(re.findall(r'I:\s+(-?[\d.]+) LUFS', o)[-1]), float(re.findall(r'Peak:\s+(-?[\d.]+) dBFS', o)[-1])


def normalize(src, dst, target, tempo=1.0):
    """Громкость к target LUFS; если пики упираются в потолок — мягкий лимитер."""
    # Сначала мягкий компрессор срезает резкие пики (шипящие), потом подгоняем громкость,
    # лимитер страхует от перегрузки. Громкость считается уже после компрессора.
    tmp = dst + '.tmp.wav'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-af',
                    # длинные паузы между предложениями (у русского голоса бывают до 2 с) сокращаем до ~0,25 с
                    'silenceremove=stop_periods=-1:stop_duration=0.2:stop_threshold=-40dB:stop_silence=0.05:detection=peak,'
                    + (f'atempo={tempo},' if tempo != 1.0 else '') +
                    'acompressor=threshold=-20dB:ratio=2.5:attack=3:release=60', tmp], check=True)
    lufs, peak = measure(tmp)
    gain = target - lufs
    af = f'volume={gain:.2f}dB'
    if peak + gain > PEAK_DB:
        af += f',alimiter=limit={10 ** ((PEAK_DB - 1.0) / 20):.3f}:level=false'
    src = tmp
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-af', af,
                    '-ar', '44100', '-ac', '1', '-c:a', 'libmp3lame', '-b:a', '64k', dst], check=True)
    os.remove(tmp)


def tts(key, lang, text, path):
    model, code = model_for(lang, text)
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
    chars = sum(len(t) for l, t in todo if not existing_source(l, t))
    print(f'Фраз всего: {len(items)}, озвучить: {len(todo)}, символов: {chars}')
    if dry:
        return
    key = None
    for i, (l, t) in enumerate(todo, 1):
        dst = os.path.join(AUDIO, fname(l, t))
        old = existing_source(l, t)
        if old:  # уже озвучено — только пересчитываем громкость
            normalize(old, dst, NORM[l][1], NORM[l][2])
            print(f'  {i}/{len(todo)} выровнено [{l}] {t}')
            continue
        key = key or open(os.path.expanduser('~/.elevenlabs_key')).read().strip()
        os.makedirs(SRC, exist_ok=True)
        raw = src_path(l, t)
        tts(key, l, t, raw)
        normalize(raw, dst, NORM[l][1], NORM[l][2])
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
