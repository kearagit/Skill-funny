"""Comedy sound effects made from math. Uses numpy when available, pure Python otherwise."""
import math
import random

RATE = 44100

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    np = None
    HAS_NUMPY = False


def _py_convolve_same(sig, ksize):
    n = len(sig)
    half = ksize // 2
    out = [0.0] * n
    s = 0.0
    for i in range(n + half):
        if i < n:
            s += sig[i]
        if i >= ksize:
            s -= sig[i - ksize]
        idx = i - half
        if 0 <= idx < n:
            out[idx] = s / ksize
    return out


def _py_pop():
    n = int(RATE * 0.09)
    phase = 0.0
    out = []
    for i in range(n):
        t = i / RATE
        f = 900.0 * math.exp(-t * 30.0) + 250.0
        phase += 2.0 * math.pi * f / RATE
        out.append(0.6 * math.sin(phase) * math.exp(-t * 40.0))
    return out


def _py_whoosh():
    n = int(RATE * 0.38)
    rng = random.Random(7)
    raw = [rng.gauss(0, 1) for _ in range(n)]
    sm = _py_convolve_same(raw, 18)
    tmax = (n - 1) / RATE
    return [0.9 * sm[i] * (math.sin(math.pi * (i / RATE) / tmax) ** 2) for i in range(n)]


def _py_boom():
    n = int(RATE * 0.7)
    rng = random.Random(3)
    phase = 0.0
    out = []
    for i in range(n):
        t = i / RATE
        f = 120.0 * math.exp(-t * 6.0) + 42.0
        phase += 2.0 * math.pi * f / RATE
        val = math.sin(phase) * math.exp(-t * 5.0)
        if i < 600:
            val += rng.gauss(0, 1) * (0.6 * (1.0 - i / 600.0))
        out.append(0.9 * val)
    return out


def _py_boing():
    n = int(RATE * 0.55)
    tmax = (n - 1) / RATE
    a = max(1, int(RATE * 0.005))
    phase = 0.0
    out = []
    for i in range(n):
        t = i / RATE
        f = 180.0 + 140.0 * (t / tmax) + 35.0 * math.sin(2.0 * math.pi * 14.0 * t)
        phase += 2.0 * math.pi * f / RATE
        env = (i / a) if i < a else 1.0
        out.append(0.5 * math.sin(phase) * math.exp(-t * 3.5) * env)
    return out


def _py_ding():
    n = int(RATE * 0.9)
    a = max(1, int(RATE * 0.005))
    out = []
    for i in range(n):
        t = i / RATE
        s = (math.sin(2.0 * math.pi * 1320.0 * t)
             + 0.4 * math.sin(2.0 * math.pi * 2640.0 * t)
             + 0.2 * math.sin(2.0 * math.pi * 3960.0 * t))
        env = (i / a) if i < a else 1.0
        out.append(0.35 * s * math.exp(-t * 5.0) * env)
    return out


def _py_drum():
    out = [0.0] * int(RATE * 1.1)
    rng = random.Random(5)
    for start, f0 in ((0.0, 170.0), (0.18, 120.0)):
        hn = int(RATE * 0.18)
        phase = 0.0
        base = int(start * RATE)
        for i in range(hn):
            t = i / RATE
            f = f0 * math.exp(-t * 9.0) + 60.0
            phase += 2.0 * math.pi * f / RATE
            out[base + i] += 0.8 * math.sin(phase) * math.exp(-t * 18.0)
    cn = int(RATE * 0.7)
    raw = [rng.gauss(0, 1) for _ in range(cn)]
    sm = _py_convolve_same(raw, 4)
    base = int(0.38 * RATE)
    for i in range(cn):
        t = i / RATE
        out[base + i] += 0.5 * (raw[i] - sm[i]) * math.exp(-t * 5.0)
    return out


def _py_tick():
    n = int(RATE * 0.03)
    return [0.4 * math.sin(2.0 * math.pi * 2200.0 * (i / RATE)) * math.exp(-(i / RATE) * 120.0) for i in range(n)]


if HAS_NUMPY:
    def _t(sec):
        return np.arange(int(RATE * sec)) / RATE

    def _env(n, attack=0.005, release=None):
        e = np.ones(n)
        a = max(1, int(RATE * attack))
        e[:a] = np.linspace(0, 1, a)
        if release:
            r = min(n, int(RATE * release))
            e[-r:] *= np.linspace(1, 0, r)
        return e

    def pop():
        t = _t(0.09)
        f = 900 * np.exp(-t * 30) + 250
        return 0.6 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 40)

    def whoosh():
        t = _t(0.38)
        rng = np.random.default_rng(7)
        n = rng.standard_normal(len(t))
        k = np.ones(18) / 18
        n = np.convolve(n, k, mode='same')
        return 0.9 * n * np.sin(np.pi * t / t[-1]) ** 2

    def boom():
        t = _t(0.7)
        f = 120 * np.exp(-t * 6) + 42
        s = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 5)
        rng = np.random.default_rng(3)
        s[:600] += rng.standard_normal(600) * np.linspace(0.6, 0, 600)
        return 0.9 * s

    def boing():
        t = _t(0.55)
        f = 180 + 140 * t / t[-1] + 35 * np.sin(2 * np.pi * 14 * t)
        return 0.5 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 3.5) * _env(len(t))

    def ding():
        t = _t(0.9)
        s = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((1320, 1), (2640, 0.4), (3960, 0.2)))
        return 0.35 * s * np.exp(-t * 5) * _env(len(t))

    def drum():
        out = np.zeros(int(RATE * 1.1))
        rng = np.random.default_rng(5)
        for start, f0 in ((0.0, 170), (0.18, 120)):
            t = _t(0.18)
            hit = np.sin(2 * np.pi * np.cumsum(f0 * np.exp(-t * 9) + 60) / RATE) * np.exp(-t * 18)
            i = int(start * RATE)
            out[i:i + len(hit)] += 0.8 * hit
        t = _t(0.7)
        cym = rng.standard_normal(len(t))
        cym = cym - np.convolve(cym, np.ones(4) / 4, mode='same')
        i = int(0.38 * RATE)
        out[i:i + len(t)] += 0.5 * cym * np.exp(-t * 5)
        return out

    def tick():
        t = _t(0.03)
        return 0.4 * np.sin(2 * np.pi * 2200 * t) * np.exp(-t * 120)

    SOUNDS = {'pop': pop, 'whoosh': whoosh, 'boom': boom, 'boing': boing, 'ding': ding, 'drum': drum, 'tick': tick}

    def get(name):
        fn = SOUNDS.get(name)
        return fn().astype(np.float32) if fn else None
else:
    SOUNDS = {
        'pop': _py_pop,
        'whoosh': _py_whoosh,
        'boom': _py_boom,
        'boing': _py_boing,
        'ding': _py_ding,
        'drum': _py_drum,
        'tick': _py_tick,
    }

    def get(name):
        fn = SOUNDS.get(name)
        return fn() if fn else None
