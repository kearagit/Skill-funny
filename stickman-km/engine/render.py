#!/usr/bin/env python3
"""Stickman comedy skit renderer (Khmer + Latin): skit JSON -> vertical 1080x1920 MP4.

  python3 engine/render.py ../skits/raise-day-km.json --voice free --out out/raise-day-km.mp4
  python3 engine/render.py ../skits/raise-day-km.json --voice none --out out/preview.mp4
  python3 engine/render.py ../skits/raise-day-km.json --still 1.5 --out frame.png
  python3 engine/render.py ../skits/raise-day-km.json --fast

Supports:
  - Khmer Unicode text with automatic Khmer font lookup (Noto Sans Khmer, Battambang, Khmer OS, Unifont)
  - Optional numpy (falls back to pure Python for SFX mixing and mouth animation)
  - System ffmpeg OR PyAV (`av`) for MP4 encoding
"""
import argparse
import functools
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import wave

from PIL import Image, ImageDraw, ImageFont

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    np = None
    HAS_NUMPY = False

try:
    import av
    HAS_AV = True
except ImportError:
    av = None
    HAS_AV = False

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import draw  # noqa: E402
import sfx  # noqa: E402
import voice  # noqa: E402

W, H, FLOOR = draw.W, draw.H, draw.FLOOR
RATE = voice.RATE
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_LATIN = os.path.join(HERE, '..', 'fonts', 'Inter-Black.otf')
HILITE = ['#ff3b6b', '#27e0c4', '#ffd43b']


def is_khmer(text):
    return any('\u1780' <= ch <= '\u17FF' for ch in text)


def _find_khmer_font():
    candidates = [
        os.path.join(HERE, '..', 'fonts', 'NotoSansKhmer-Bold.ttf'),
        os.path.join(HERE, '..', 'fonts', 'NotoSansKhmer-Regular.ttf'),
        os.path.join(HERE, '..', 'fonts', 'Battambang-Bold.ttf'),
        os.path.join(HERE, '..', 'fonts', 'Hanuman-Bold.ttf'),
        '/usr/share/fonts/truetype/noto/NotoSansKhmer-Bold.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansKhmer-Regular.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansKhmerUI-Bold.ttf',
        '/usr/share/fonts/truetype/khmer/KhmerOSbattambang.ttf',
        '/usr/share/fonts/truetype/khmer/KhmerOSsys.ttf',
        '/usr/share/fonts/opentype/unifont/unifont.otf',
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    fc = shutil.which('fc-match')
    if fc:
        try:
            out = subprocess.check_output([fc, '-f', '%{file}', ':lang=km:weight=bold'], text=True).strip()
            if out and os.path.exists(out):
                return out
        except Exception:
            pass
    return FONT_LATIN


FONT_KHMER = _find_khmer_font()


@functools.lru_cache(maxsize=128)
def _load_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


def font(size, text=''):
    if text and is_khmer(text):
        return _load_font(FONT_KHMER, size)
    return _load_font(FONT_LATIN, size)


# ------------------------------------------------------------------ skit loading

def load(path, voice_override=None):
    sk = json.load(open(path, encoding='utf8'))
    sk['_dir'] = os.path.dirname(os.path.abspath(path))
    sk['voice'] = voice_override or sk.get('voice', 'free')
    cast = sk['cast']
    names = list(cast)
    xs = {1: [540], 2: [300, 780], 3: [210, 540, 870]}.get(
        len(names), [200 + i * 680 / max(1, len(names) - 1) for i in range(len(names))]
    )
    for i, n in enumerate(names):
        c = cast[n]
        c.setdefault('x', xs[i])
        c.setdefault('scale', 1.3)
        c.setdefault('facing', 1 if c['x'] < 540 else -1)
        c['slot'] = i
        c['face'], c['pose'] = c.get('face', 'normal'), c.get('pose', 'idle')
    for ln in sk['lines']:
        if ln['who'] not in cast:
            raise SystemExit(f"Line speaker '{ln['who']}' is not in cast {names}")
        words = ln['say'].split()
        ln['_words'] = [(w.replace('*', ''), '*' in w) for w in words]
        ln['_tts'] = re.sub(r'\*', '', ln['say'])
    return sk


# ------------------------------------------------------------------ audio

def decode(path):
    if shutil.which('ffmpeg'):
        out = subprocess.run([voice.ffmpeg_bin(), '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(RATE), '-'],
                             check=True, capture_output=True).stdout
        if HAS_NUMPY:
            return np.frombuffer(out, dtype=np.float32).copy()
        return list(struct.unpack(f'<{len(out) // 4}f', out))
    if HAS_AV:
        container = av.open(path)
        resampler = av.AudioResampler(format='flt', layout='mono', rate=RATE)
        samples = []
        for frame in container.decode(audio=0):
            for rframe in resampler.resample(frame):
                buf = bytes(rframe.planes[0])
                samples.extend(struct.unpack(f'<{rframe.samples}f', buf[:rframe.samples * 4]))
        container.close()
        return np.array(samples, dtype=np.float32) if HAS_NUMPY else samples
    raise SystemExit('Neither ffmpeg nor PyAV (av) is available to decode audio.')


def build_audio(sk):
    prov = sk['voice']
    cache = os.path.join(sk['_dir'], '.voice-cache')
    for i, ln in enumerate(sk['lines']):
        if prov == 'none':
            ln['_pcm'] = None
            char_count = len(ln['_tts'])
            ln['_dur'] = max(1.6, min(3.4, 0.7 + 0.065 * char_count))
            continue
        mem = sk['cast'][ln['who']]
        v = voice.voice_for(prov, mem, mem['slot'])
        src = os.path.join(sk['_dir'], 'voices', f'line{i + 1:02d}.mp3') if prov == 'files' else None
        if prov == 'files' and not os.path.exists(src):
            raise SystemExit(f'Missing {src} (files mode needs one recording per line).')
        print(f'  voice {i + 1}/{len(sk["lines"])}: {ln["_tts"][:50]}')
        ln['_pcm'] = decode(voice.make_line(prov, ln['_tts'], v, cache, src))
        ln['_dur'] = len(ln['_pcm']) / RATE
    t = float(sk.get('lead', 0.25))
    for ln in sk['lines']:
        ln['_t0'] = t
        ln['_t1'] = t + ln['_dur']
        t = ln['_t1'] + float(ln.get('pause', 0.22))
    sk['_end_lines'] = sk['lines'][-1]['_t1'] + float(sk.get('tail', 1.1))
    sk['_card'] = 1.4 if sk.get('handle') and sk.get('endcard', True) else 0
    sk['_total'] = sk['_end_lines'] + sk['_card']


def mix_audio(sk, music=None):
    n = int(sk['_total'] * RATE) + RATE // 2
    if HAS_NUMPY:
        mix = np.zeros(n, dtype=np.float32)

        def put(sig, t, vol=1.0):
            if sig is None:
                return
            i = int(t * RATE)
            j = min(n, i + len(sig))
            mix[i:j] += np.asarray(sig[:j - i], dtype=np.float32) * vol
    else:
        mix = [0.0] * n

        def put(sig, t, vol=1.0):
            if sig is None:
                return
            i = int(t * RATE)
            end = min(n, i + len(sig))
            for k in range(i, end):
                mix[k] += sig[k - i] * vol

    prev = None
    for ln in sk['lines']:
        put(ln['_pcm'], ln['_t0'])
        shot = ln.get('shot', 'wide')
        if prev is not None and shot != prev and shot in ('close', 'medium'):
            put(sfx.get('whoosh'), max(0, ln['_t0'] - 0.18), 0.24)
        prev = shot
        names = ln.get('sfx', [])
        for s in ([names] if isinstance(names, str) else names):
            put(sfx.get(s), ln['_t0'], 0.55)
        if ln.get('after_sfx'):
            put(sfx.get(ln['after_sfx']), ln['_t1'] + 0.05, 0.62)
    if sk['_card']:
        put(sfx.get('pop'), sk['_end_lines'], 0.6)
    if music and os.path.exists(music):
        bed = decode(music)
        blen = len(bed)
        if blen:
            if HAS_NUMPY:
                reps = int(math.ceil(n / blen))
                mix += np.tile(bed, reps)[:n] * 0.12
            else:
                for k in range(n):
                    mix[k] += bed[k % blen] * 0.12
    if HAS_NUMPY:
        peak = float(np.max(np.abs(mix))) or 1.0
        mix = mix / peak * 0.95 if peak > 0.95 else mix
        return mix
    peak = max((abs(x) for x in mix), default=0.0) or 1.0
    if peak > 0.95:
        scale = 0.95 / peak
        mix = [x * scale for x in mix]
    return mix


def envelope(ln, fps):
    """0..1 mouth opening per frame for a line."""
    frames = int(math.ceil(ln['_dur'] * fps)) + 1
    if ln['_pcm'] is None:
        return [0.55 + 0.45 * math.sin(i * 2.1) if i % 5 else 0.15 for i in range(frames)]
    hop = RATE // fps
    pcm = ln['_pcm']
    if HAS_NUMPY:
        rms = np.array([
            float(np.sqrt(np.mean(pcm[i * hop:(i + 1) * hop] ** 2) + 1e-9)) if len(pcm[i * hop:(i + 1) * hop]) else 0.0
            for i in range(frames)
        ])
        ref = np.percentile(rms, 90) or 1.0
        return np.clip(rms / ref, 0, 1)
    rms = []
    for i in range(frames):
        chunk = pcm[i * hop:(i + 1) * hop]
        if chunk:
            rms.append(math.sqrt(sum(x * x for x in chunk) / len(chunk) + 1e-9))
        else:
            rms.append(0.0)
    srms = sorted(rms)
    ref = srms[int(0.9 * (len(srms) - 1))] if srms else 1.0
    ref = ref or 1.0
    return [min(1.0, max(0.0, x / ref)) for x in rms]


# ------------------------------------------------------------------ camera

def shot_cam(sk, ln):
    shot = ln.get('shot', 'wide')
    who = sk['cast'][ln.get('focus', ln['who'])]
    s = who['scale']
    if shot == 'close':
        cx, cy, z = who['x'] + who['facing'] * 25 * s, FLOOR - 560 * s, 2.35
    elif shot == 'medium':
        cx, cy, z = who['x'] + who['facing'] * 60 * s, FLOOR - 430 * s, 1.55
    else:
        cx, cy, z = 540, 960, 1.0
    hw, hh = W / 2 / z, H / 2 / z
    cx = min(max(cx, -560 + hw), W + 560 - hw)
    cy = min(max(cy, -380 + hh), H + 760 - hh)
    return cx, cy, z


# ------------------------------------------------------------------ captions

def chunks(ln):
    words = ln['_words']
    km = is_khmer(ln['_tts'])
    max_words = 3 if not km else 3
    max_chars = 24 if km else 15
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or len(' '.join(x[0] for x in cur + [w])) > max_chars):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    total = sum(len(w[0]) + 2 for w in words) or 1
    t, res = 0.0, []
    for c in out:
        share = sum(len(w[0]) + 2 for w in c) / total
        res.append((t * ln['_dur'], c))
        t += share
    return res


def caption_img(words, color_i):
    joined = ' '.join(w for w, _ in words)
    km = is_khmer(joined)
    fsize = 70 if km else 96
    stroke = 5 if km else 10
    lh = 114 if km else 112
    f = font(fsize, joined)
    d = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    toks = [(w if km else w.upper(), hl) for w, hl in words]
    space_w = d.textlength(' ', font=f)
    widths = [d.textlength(t, font=f) + space_w for t, _ in toks]
    lines, cur, cw = [], [], 0
    for tok, wd in zip(toks, widths):
        if cur and cw + wd > 940:
            lines.append(cur)
            cur, cw = [], 0
        cur.append((tok, wd))
        cw += wd
    lines.append(cur)
    img = Image.new('RGBA', (1000, lh * len(lines) + 56), (0, 0, 0, 0))
    dd = ImageDraw.Draw(img)
    for li, ln in enumerate(lines):
        total_w = sum(w for _, w in ln) - space_w
        x = (1000 - total_w) / 2
        y = 24 + li * lh
        for (tok, hl), wd in ln:
            col = HILITE[color_i % len(HILITE)] if hl else '#ffffff'
            dd.text((x + 4, y + 6), tok, font=f, fill=(0, 0, 0, 175), stroke_width=stroke, stroke_fill=(0, 0, 0, 175))
            dd.text((x, y), tok, font=f, fill=col, stroke_width=stroke, stroke_fill=(15, 15, 20))
            x += wd
    return img


# ------------------------------------------------------------------ frames

class Renderer:
    def __init__(self, sk, fps):
        self.sk, self.fps = sk, fps
        self.bg_cache, self.cap_cache = {}, {}
        rnd = random.Random(11)
        self.blinks = {n: [rnd.uniform(0.8, 3.2) + k * 3.1 for k in range(60)] for n in sk['cast']}
        for ln in sk['lines']:
            ln['_env'] = envelope(ln, fps)
            ln['_caps'] = chunks(ln)

    def bg(self, cam):
        key = tuple(round(v, 2) for v in cam)
        if key not in self.bg_cache:
            im = draw.new_canvas(2)
            pen = draw.Pen(im, (*cam, 0, 0))
            draw.SCENES.get(self.sk.get('scene', 'jail'), draw.bg_plain)(pen, self.sk.get('props', []))
            if self.sk.get('sign'):
                draw.draw_sign(pen, self.sk['sign'], font(int(84 * pen.k), self.sk['sign']))
            self.bg_cache[key] = im.reduce(2)
        return self.bg_cache[key]

    def state_at(self, t):
        lines = self.sk['lines']
        idx = 0
        for i, ln in enumerate(lines):
            if t >= ln['_t0'] - 0.05:
                idx = i
        return idx, lines[idx]

    def frame(self, t):
        sk = self.sk
        if sk['_card'] and t >= sk['_end_lines']:
            return self.card(t - sk['_end_lines'])
        idx, ln = self.state_at(t)
        cx, cy, z0 = shot_cam(sk, ln)
        if sk.get('end_shot') and idx == len(sk['lines']) - 1 and t > ln['_t1'] + 0.3:
            cx, cy, z0 = shot_cam(sk, dict(ln, shot=sk['end_shot']))
        span = max(0.4, (sk['lines'][idx + 1]['_t0'] if idx + 1 < len(sk['lines']) else sk['_end_lines']) - ln['_t0'])
        prog = min(1, max(0, (t - ln['_t0']) / span))
        m = 1 + 0.045 * prog
        ox = oy = 0.0
        if ln.get('shake') and 0 <= t - ln['_t0'] < 0.5:
            a = 22 * (1 - (t - ln['_t0']) / 0.5)
            ox, oy = a * math.sin(t * 93), a * math.cos(t * 71)
            m += 0.06
        base = self.bg((cx, cy, z0))
        cw, ch = W / m, H / m
        x0 = min(max(0.0, (W - cw) / 2 - ox / m), W - cw)
        y0 = min(max(0.0, (H - ch) / 2 - oy / m), H - ch)
        frame = base.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch)).convert('RGBA')
        layer = Image.new('RGBA', (W * 2, H * 2), (0, 0, 0, 0))
        pen = draw.Pen(layer, (cx, cy, z0 * m, ox, oy))
        self.people(pen, t, idx, ln)
        frame.alpha_composite(layer.reduce(2))
        if ln.get('flash') and 0 <= t - ln['_t0'] < 0.09:
            frame.alpha_composite(Image.new('RGBA', (W, H), (255, 255, 255, 170)))
        self.caption(frame, t, idx, ln)
        if sk.get('handle'):
            htxt = sk['handle']
            ImageDraw.Draw(frame).text(
                (44, H * 0.115), htxt, font=font(32, htxt),
                fill=(255, 255, 255, 190), anchor='lm', stroke_width=3, stroke_fill=(0, 0, 0, 140)
            )
        return frame.convert('RGB')

    def people(self, pen, t, idx, ln):
        sk = self.sk
        cur = {n: {'face': c['face'], 'pose': c['pose'], 'mark': None} for n, c in sk['cast'].items()}
        for j in range(idx + 1):
            L = sk['lines'][j]
            if j == idx and t < L['_t0']:
                break
            cur[L['who']].update(face=L.get('face', cur[L['who']]['face']), pose=L.get('pose', 'idle'),
                                 mark=L.get('mark') if j == idx else None)
            r = L.get('react', {})
            for n in sk['cast']:
                if n == L['who']:
                    continue
                rv = r if isinstance(r, str) else r.get(n)
                if isinstance(rv, str):
                    cur[n]['face'] = rv
                elif isinstance(rv, dict):
                    cur[n].update({k: v for k, v in rv.items() if k in ('face', 'pose')})
                    if j == idx:
                        cur[n]['mark'] = rv.get('mark')
                if j == idx and n != L['who'] and not isinstance(rv, dict):
                    cur[n]['mark'] = None
        spk = sk['cast'][ln['who']]
        for n, c in sk['cast'].items():
            talking = n == ln['who'] and ln['_t0'] <= t <= ln['_t1']
            amp = 0.0
            if talking:
                i = int((t - ln['_t0']) * self.fps)
                amp = float(ln['_env'][min(i, len(ln['_env']) - 1)])
            target = spk if n != ln['who'] else min(
                (o for k, o in sk['cast'].items() if k != n),
                key=lambda o: abs(o['x'] - c['x']), default=c
            )
            look = 1 if target['x'] > c['x'] else -1
            blink = any(b <= t < b + 0.12 for b in self.blinks[n])
            bob = math.sin(t * 2.4 + c['slot']) * 4
            st = dict(x=c['x'], y=FLOOR + bob * 0.3, facing=c['facing'], outfit=c.get('outfit', 'casual'),
                      head=c.get('head', '#ffffff'), shirt=c.get('shirt'), pants=c.get('pants'),
                      face=cur[n]['face'], pose=cur[n]['pose'], talk=amp, blink=blink, scale=c['scale'],
                      look=look, t=t)
            draw.stickman(pen, st)
            if cur[n]['mark']:
                R = 92 * c['scale']
                draw.mark(pen, cur[n]['mark'], c['x'], FLOOR - 540 * c['scale'] - R * 1.5, R, font)

    def caption(self, frame, t, idx, ln):
        if not (ln['_t0'] <= t <= ln['_t1'] + 0.25):
            return
        caps = ln['_caps']
        k = 0
        for i, (ct, _) in enumerate(caps):
            if t - ln['_t0'] >= ct:
                k = i
        key = (idx, k)
        if key not in self.cap_cache:
            self.cap_cache[key] = caption_img(caps[k][1], idx)
        img = self.cap_cache[key]
        age = t - ln['_t0'] - caps[k][0]
        s = 1 + 0.16 * max(0, 1 - age / 0.12)
        if s > 1.001:
            img = img.resize((int(img.width * s), int(img.height * s)), Image.BILINEAR)
        y = int(H * float(self.sk.get('caption_y', 0.70)))
        frame.alpha_composite(img, (int((W - img.width) / 2), int(y - img.height / 2)))

    def card(self, t):
        im = Image.new('RGBA', (W, H), (14, 15, 24, 255))
        d = ImageDraw.Draw(im)
        s = min(1, t / 0.25)
        txt = self.sk.get('endcard_text', 'FOLLOW FOR PART 2')
        sz = int((56 if is_khmer(txt) else 70) * (0.8 + 0.2 * s))
        d.text((W / 2, H * 0.43), txt, font=font(sz, txt), fill='#ffffff', anchor='mm')
        d.rounded_rectangle([W / 2 - 330, H * 0.5, W / 2 + 330, H * 0.5 + 110], 55, fill='#ff3b6b')
        htxt = self.sk['handle']
        d.text((W / 2, H * 0.5 + 55), htxt, font=font(54, htxt), fill='#ffffff', anchor='mm')
        return im.convert('RGB')


# ------------------------------------------------------------------ export

def _fmt_srt_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms -= 1000
        s += 1
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def _write_srt(path, sk):
    blocks = []
    for i, ln in enumerate(sk['lines'], 1):
        blocks.append(f"{i}\n{_fmt_srt_time(ln['_t0'])} --> {_fmt_srt_time(ln['_t1'])}\n{ln['_tts']}\n")
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(blocks))


def _write_wav(path, samples):
    clipped = [max(-1.0, min(1.0, float(x))) for x in samples]
    pcm_bytes = struct.pack(f'<{len(clipped)}h', *(int(x * 32767) for x in clipped))
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm_bytes)


def _export_with_pyav(r, n, fps, samples, out):
    container = av.open(out, mode='w', options={'movflags': '+faststart'})
    vstream = container.add_stream('libx264', rate=fps)
    vstream.width = W
    vstream.height = H
    vstream.pix_fmt = 'yuv420p'
    vstream.options = {'crf': '20', 'preset': 'veryfast'}

    astream = container.add_stream('aac', rate=RATE)
    astream.layout = 'mono'
    astream.bit_rate = 160000

    for i in range(n):
        img = r.frame(i / fps)
        vframe = av.VideoFrame.from_image(img)
        vframe = vframe.reformat(width=W, height=H, format='yuv420p')
        for packet in vstream.encode(vframe):
            container.mux(packet)
        if i % fps == 0:
            print(f'  {i / fps:4.1f}s', end='\r', flush=True)
    for packet in vstream.encode():
        container.mux(packet)

    # Mux audio in chunks matching total duration
    total_samples = min(len(samples), int((n / fps) * RATE))
    chunk_size = 1024
    pts = 0
    for start in range(0, total_samples, chunk_size):
        chunk = samples[start:start + chunk_size]
        s16 = struct.pack(f'<{len(chunk)}h', *(int(max(-1.0, min(1.0, float(x))) * 32767) for x in chunk))
        aframe = av.AudioFrame(format='s16', layout='mono', samples=len(chunk))
        aframe.sample_rate = RATE
        aframe.planes[0].update(s16)
        aframe.pts = pts
        pts += len(chunk)
        for packet in astream.encode(aframe):
            container.mux(packet)
    for packet in astream.encode():
        container.mux(packet)
    container.close()


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('skit')
    ap.add_argument('--voice', choices=['free', 'elevenlabs', 'openrouter', 'files', 'none'])
    ap.add_argument('--out')
    ap.add_argument('--fast', action='store_true', help='15 fps draft')
    ap.add_argument('--still', type=float, help='save one PNG frame at this second')
    ap.add_argument('--srt-only', action='store_true', help='export only the UTF-8 SRT subtitle file')
    ap.add_argument('--music', help='optional royalty-free music file, mixed quietly')
    a = ap.parse_args()
    sk = load(a.skit, a.voice)
    fps = 15 if a.fast else 30
    base = os.path.splitext(os.path.basename(a.skit))[0]
    print(f'Skit: {sk.get("title", base)} | voice: {sk["voice"]} | khmer font: {FONT_KHMER}')
    if any(is_khmer(ln['_tts']) for ln in sk['lines']) and FONT_KHMER.endswith('unifont.otf'):
        print('WARNING: Only unifont.otf found for Khmer; subscripts (ជើងអក្សរ) will NOT shape properly. '
              'Place NotoSansKhmer-Bold.ttf in stickman-km/fonts/ or install fonts-noto-core.')
    build_audio(sk)
    out = a.out or os.path.join('out', base + '.mp4')
    srt_path = os.path.splitext(out)[0] + '.srt'
    os.makedirs(os.path.dirname(os.path.abspath(srt_path)), exist_ok=True)
    _write_srt(srt_path, sk)
    print(f'Subtitles: {srt_path}')
    if a.srt_only:
        return
    r = Renderer(sk, fps)
    if a.still is not None:
        still_out = a.out or f'{base}-{a.still:.1f}s.png'
        os.makedirs(os.path.dirname(os.path.abspath(still_out)), exist_ok=True)
        r.frame(a.still).save(still_out)
        print('Saved', still_out)
        return
    samples = mix_audio(sk, a.music)
    n = int(sk['_total'] * fps)
    print(f'Rendering {n} frames ({sk["_total"]:.1f}s at {fps} fps)...')
    if shutil.which('ffmpeg'):
        wav = out + '.wav'
        _write_wav(wav, samples)
        ff = subprocess.Popen(
            [voice.ffmpeg_bin(), '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
             '-s', f'{W}x{H}', '-r', str(fps), '-i', '-', '-i', wav, '-c:v', 'libx264',
             '-preset', 'veryfast' if a.fast else 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out],
            stdin=subprocess.PIPE
        )
        for i in range(n):
            ff.stdin.write(r.frame(i / fps).tobytes())
            if i % fps == 0:
                print(f'  {i / fps:4.1f}s', end='\r', flush=True)
        ff.stdin.close()
        ff.wait()
        os.remove(wav)
        if ff.returncode:
            raise SystemExit('ffmpeg failed')
    elif HAS_AV:
        _export_with_pyav(r, n, fps, samples, out)
    else:
        raise SystemExit('Neither ffmpeg nor PyAV (av) is installed.')
    print(f'\nDone: {out}')


if __name__ == '__main__':
    main()
