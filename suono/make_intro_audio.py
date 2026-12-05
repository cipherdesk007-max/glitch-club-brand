#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Glitch Club - 4 s logo intro, sound design.

Everything here is synthesized from scratch with numpy/scipy: no samples, no
external audio, no borrowed melodies. Fixed random seeds, so running

    python3 make_intro_audio.py              # -> intro_audio.wav next to this script
    python3 make_intro_audio.py out.wav      # -> custom path
    python3 make_intro_audio.py --stems DIR  # also dump every stem (debug / remix)
    python3 make_intro_audio.py --frame-offset -1 out.wav
                                             # slide every event by N picture frames

regenerates the same file every time.

--frame-offset: the times below are the nominal ones from the brief (an event
"at frame F" sounds at F/30 s). In an MP4 built from frame_0001.png onward,
file frame_F is on screen from (F-1)/30 s. So if the renderer keys the first
landing on its frame 45 and writes it as frame_0045.png, the picture is one
frame ahead of these times: use --frame-offset -1 to make the sound land on
exactly that frame. The default (0) follows the brief and is never early.

Output: 4.000 s (192000 samples), 48 kHz, stereo, 24-bit PCM WAV,
        -14 LUFS integrated, true peak <= -1 dBTP, last samples exactly zero.

Picture timeline this is cut to (30 fps, 120 frames; 1 frame = 1600 samples):
    0.00-0.35  fade in from black          -> ocean / wind bed fades in
    0.00-1.30  low glide over the water    -> riser (noise sweep + rising pad)
    1.30-1.90  ten letters start to fall   -> tension hold + reverse swell
    1.50-2.10  letters land, 1 every 2 fr  -> ten metallic thud ticks, L -> R
    2.10       last letter lands           -> sub impact + Emaj9 synthwave stab
    2.15-2.90  glint sweeps left to right  -> soft high shine sweep, L -> R
    2.90-3.60  hold                        -> chord sustains, slowly decays
    3.60-4.00  fade to black               -> fade to digital silence
"""
import os
import sys
import wave

import numpy as np
from scipy import signal
from scipy.ndimage import minimum_filter1d, uniform_filter1d

# --------------------------------------------------------------------------
# Timeline / global constants (edit here if the picture timing changes)
# --------------------------------------------------------------------------
SR = 48000
FPS = 30
DUR = 4.0
N = int(round(SR * DUR))                       # 192000 samples
SEED = 20261204

T_FADE_IN = 0.35                                # picture fade-in end
T_RISE_END = 1.30                               # camera glide end / riser peak
LAND_FRAMES = [45 + 2 * i for i in range(10)]   # letter landings, in frames
T_LAND = [f / FPS for f in LAND_FRAMES]         # 1.500 ... 2.100 s
T_HIT = T_LAND[-1]                              # 2.100 s  (frame 63)
T_GLINT = (2.15, 2.90)                          # glint sweep
T_FADE_OUT = (3.60, 4.00)                       # picture fade-out
END_ZERO_MS = 5.0                               # guaranteed digital zero at the tail

TARGET_LUFS = -14.0
CEILING_DBTP = -1.3                             # limiter ceiling (target is <= -1.0)

TWO_PI = 2.0 * np.pi
T = np.arange(N) / SR

# E major: the stab is Emaj9, the riser sits on B (the dominant) and resolves.
NOTE = {
    "E1": 41.203, "B1": 61.735, "E2": 82.407, "B2": 123.471, "E3": 164.814,
    "B3": 246.942, "D#4": 311.127, "F#4": 369.994, "G#4": 415.305,
    "B4": 493.883, "C#5": 554.365, "E5": 659.255, "F#5": 739.989,
    "G#5": 830.609, "B5": 987.767, "C#6": 1108.731, "D#6": 1244.508,
    "E6": 1318.510, "F#6": 1479.978, "G#6": 1661.219, "B6": 1975.533,
    "E7": 2637.020, "F#7": 2959.955, "G#7": 3322.438, "B7": 3951.066,
    "C#8": 4434.922, "E8": 5274.041,
}
# ten letter ticks: rising E-major pentatonic, B4 -> G#6
TICK_NOTES = ["B4", "C#5", "E5", "F#5", "G#5", "B5", "C#6", "E6", "F#6", "G#6"]


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def rng_for(k):
    """Independent, reproducible generator per element."""
    return np.random.default_rng([SEED, k])


def db(x):
    return 10.0 ** (x / 20.0)


def to_db(x):
    return 20.0 * np.log10(max(float(x), 1e-12))


def smooth01(u):
    """Raised-cosine 0..1 ramp for u in 0..1 (clipped)."""
    u = np.clip(u, 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * u)


def ramp(t, t0, t1):
    """Raised-cosine ramp 0->1 between t0 and t1."""
    return smooth01((t - t0) / max(t1 - t0, 1e-9))


def pan_gains(p):
    """Constant-power pan, p in [-1 (L) .. +1 (R)]. Works on scalars and arrays."""
    th = (np.clip(p, -1.0, 1.0) + 1.0) * (np.pi / 4.0)
    return np.cos(th), np.sin(th)


def pan(mono, p):
    gl, gr = pan_gains(p)
    return np.stack([mono * gl, mono * gr], axis=1)


def ms_to_lr(mid, side, width):
    """Mid/side -> L/R. The mono sum is always exactly 2*mid (mono-safe)."""
    return np.stack([mid + width * side, mid - width * side], axis=1)


def place(dst, src, t0):
    """Add src (n,2) or (n,) into dst (N,2) starting at time t0 (s)."""
    i0 = int(round(t0 * SR))
    if src.ndim == 1:
        src = np.stack([src, src], axis=1)
    n = min(len(src), len(dst) - i0)
    if n > 0:
        dst[i0:i0 + n] += src[:n]
    return dst


def edge_fade(x, a_ms=1.0, r_ms=10.0):
    """Short raised-cosine fades at both ends of an element (click safety)."""
    x = np.array(x, dtype=float, copy=True)
    na = max(int(a_ms * 1e-3 * SR), 1)
    nr = max(int(r_ms * 1e-3 * SR), 1)
    fa = smooth01(np.arange(na) / na)
    fr = smooth01(np.arange(nr) / nr)[::-1]
    if x.ndim == 1:
        x[:na] *= fa
        x[-nr:] *= fr
    else:
        x[:na] *= fa[:, None]
        x[-nr:] *= fr[:, None]
    return x


def rms_db(x, t0, t1):
    seg = x[int(t0 * SR):int(t1 * SR)]
    return to_db(np.sqrt(np.mean(seg ** 2)))


def set_rms(x, target_db, t0, t1):
    return x * db(target_db - rms_db(x, t0, t1))


def set_peak(x, target_db):
    return x * (db(target_db) / max(np.abs(x).max(), 1e-12))


def stft_shape(x, gain_fn, nfft=1024):
    """Zero-phase, time-varying spectral shaping (STFT, 75 % overlap, Hann).
    gain_fn(f[None, :], t[:, None]) -> real gain matrix (frames x bins)."""
    hop = nfft // 4
    win = np.hanning(nfft + 1)[:-1]
    pad = nfft
    xp = np.concatenate([np.zeros(pad), x, np.zeros(pad + nfft)])
    nfr = (len(xp) - nfft) // hop + 1
    idx = np.arange(nfft)[None, :] + hop * np.arange(nfr)[:, None]
    spec = np.fft.rfft(xp[idx] * win, axis=1)
    f = np.fft.rfftfreq(nfft, 1.0 / SR)
    tc = (hop * np.arange(nfr) + nfft / 2 - pad) / SR
    gain = gain_fn(f[None, :], tc[:, None])
    frames = np.fft.irfft(spec * gain, n=nfft, axis=1) * win
    y = np.zeros(len(xp))
    wsum = np.zeros(len(xp))
    np.add.at(y, idx, frames)
    np.add.at(wsum, idx, np.broadcast_to(win ** 2, idx.shape))
    y /= np.maximum(wsum, 1e-9)
    return y[pad:pad + len(x)]


def lp_mag(f, fc, order=4):
    return 1.0 / np.sqrt(1.0 + (f / fc) ** (2 * order))


def hp_mag(f, fc, order=2):
    r = (f / fc) ** (2 * order)
    return np.sqrt(r / (1.0 + r))


def saw_stack(n, f0, fc, rng, voices=7, detune=12.0, spread=0.7, order=4,
              res=0.0, fmax=16000.0):
    """Detuned saw stack, built additively (alias-free), with a time-varying
    low-pass applied per harmonic (so the filter is exact and zero-phase).
    f0: Hz, scalar or per-sample array.  fc: cutoff in Hz, per-sample array.
    Returns stereo (n, 2)."""
    f0 = np.broadcast_to(np.asarray(f0, dtype=float), (n,))
    fc = np.broadcast_to(np.asarray(fc, dtype=float), (n,))
    k_max = max(int(min(fmax, 3.2 * fc.max()) // f0.min()), 1)
    base = TWO_PI * np.cumsum(f0) / SR
    if voices > 1:
        pos = np.linspace(-1.0, 1.0, voices)
        cents = detune * np.sign(pos) * np.abs(pos) ** 1.3
        cents = cents + rng.uniform(-0.8, 0.8, voices)
        pans = spread * pos * np.where(np.arange(voices) % 2 == 0, 1.0, -1.0)
        level = 1.0 - 0.35 * np.abs(pos)
    else:
        cents, pans, level = np.zeros(1), np.zeros(1), np.ones(1)
    ratio = 2.0 ** (cents / 1200.0)
    phi = rng.uniform(0.0, TWO_PI, voices)
    gl, gr = pan_gains(pans)
    out = np.zeros((n, 2))
    for k0 in range(1, k_max + 1, 16):
        ks = np.arange(k0, min(k0 + 16, k_max + 1), dtype=float)[:, None]
        fk = ks * f0[None, :]
        r = fk / fc[None, :]
        amp = 1.0 / np.sqrt(1.0 + r ** (2 * order))
        if res:
            amp = amp * (1.0 + res * np.exp(-0.5 * (np.log2(r) / 0.22) ** 2))
        amp = amp * (fk < fmax) / ks
        for v in range(voices):
            th = base * ratio[v] + phi[v]
            s = (amp * np.sin(ks * th[None, :])).sum(axis=0) * level[v]
            out[:, 0] += gl[v] * s
            out[:, 1] += gr[v] * s
    return out * (2.0 / np.pi) / np.sqrt(voices)


# --------------------------------------------------------------------------
# Elements
# --------------------------------------------------------------------------
def ocean_bed():
    """Airy ocean / wind bed: shaped noise, slow surf swell, gentle movement."""
    rng = rng_for(1)
    ph = rng.uniform(0, TWO_PI, 4)

    def mask(f, t):
        f = np.maximum(f, 1.0)
        tilt = (f / 1000.0) ** -0.55                              # pink-ish
        surf_fc = 2600.0 * 2.0 ** (0.9 * np.sin(TWO_PI * 0.45 * t + ph[0]))
        body = hp_mag(f, 140.0, 2) * lp_mag(f, surf_fc, 2)
        wind_f = 780.0 * 2.0 ** (0.45 * np.sin(TWO_PI * 0.27 * t + ph[1]))
        wind = 1.0 + 1.6 * np.exp(-0.5 * (np.log2(f / wind_f) / 0.30) ** 2)
        air = 1.0 + 0.9 * hp_mag(f, 6000.0, 2)                    # a little "air"
        return tilt * body * wind * air

    mid = stft_shape(rng.standard_normal(N), mask, 2048)
    side = stft_shape(rng.standard_normal(N), mask, 2048)
    swell = 0.78 + 0.22 * np.sin(TWO_PI * 0.55 * T + ph[2])       # surf breathing
    x = ms_to_lr(mid, side, 0.55) * swell[:, None]
    drift = 0.22 * np.sin(TWO_PI * 0.31 * T + ph[3])              # gentle L/R drift
    gl, gr = pan_gains(drift)
    x[:, 0] *= gl * np.sqrt(2.0)
    x[:, 1] *= gr * np.sqrt(2.0)
    x *= ramp(T, 0.0, T_FADE_IN)[:, None]                          # fade in from black
    return x


def riser_noise():
    """Filtered-noise sweep opening up towards 1.30 s, then whooshing past."""
    rng = rng_for(2)

    def mask(f, t):
        f = np.maximum(f, 1.0)
        u = np.clip(t / T_RISE_END, 0.0, 1.0)
        f_hi = 380.0 * (10500.0 / 380.0) ** (u ** 1.25)
        f_lo = 130.0 * (700.0 / 130.0) ** (u ** 1.6)
        edge = 1.0 + 1.1 * np.exp(-0.5 * (np.log2(f / f_hi) / 0.28) ** 2)
        return hp_mag(f, f_lo, 2) * lp_mag(f, f_hi, 3) * edge * (f / 1000.0) ** -0.35

    mid = stft_shape(rng.standard_normal(N), mask)
    side = stft_shape(rng.standard_normal(N), mask)
    u = np.clip(T / T_RISE_END, 0.0, 1.0)
    env = 0.02 + 0.98 * u ** 2.3
    after = T > T_RISE_END
    env[after] = np.exp(-(T[after] - T_RISE_END) / 0.075)          # whoosh passes
    env *= 1.0 - ramp(T, 1.55, 1.80)
    env *= ramp(T, 0.0, 0.10)
    width = 0.20 + 0.45 * u                                        # opens up in stereo
    return np.stack([(mid + width * side) * env, (mid - width * side) * env], axis=1)


def riser_tone():
    """Rising pad on the dominant (B2 -> B3), filter opening; then a held,
    lightly pulsing B3 under the falling letters, released into the hit."""
    rng = rng_for(3)
    n = int(round(T_HIT * SR))
    t = T[:n]
    u = np.clip(t / T_RISE_END, 0.0, 1.0)
    f = NOTE["B2"] * 2.0 ** (u ** 1.7)                             # glide up one octave
    fc = 260.0 * (4200.0 / 260.0) ** (u ** 1.15)
    hold = t > T_RISE_END
    fc[hold] = 1700.0 + 2500.0 * np.exp(-(t[hold] - T_RISE_END) / 0.18)
    low = saw_stack(n, f, fc, rng, voices=5, detune=15.0, spread=0.45, res=0.35)
    high = saw_stack(n, 2.0 * f, fc * 1.3, rng, voices=3, detune=10.0, spread=0.6)
    x = low + 0.32 * high
    env = 0.03 + 0.97 * u ** 2.0
    env[hold] = 0.42 + 0.58 * np.exp(-(t[hold] - T_RISE_END) / 0.12)
    # 15 Hz pulse = one beat per letter (2 frames), fades in while they fall
    trem_depth = 0.22 * ramp(t, T_RISE_END, T_LAND[0])
    trem = 1.0 - trem_depth * (0.5 - 0.5 * np.cos(TWO_PI * 15.0 * (t - T_LAND[0])))
    env *= trem
    env *= ramp(t, 0.0, 0.08)
    env *= 1.0 - ramp(t, T_HIT - 0.045, T_HIT - 0.004)             # clear space for the hit
    out = np.zeros((N, 2))
    out[:n] = x * env[:, None]
    return out


def riser_rumble():
    """Low dominant (B1) swell under the riser; gone before the sub impact."""
    u = np.clip(T / T_RISE_END, 0.0, 1.0)
    env = u ** 1.6 * (1.0 - ramp(T, T_RISE_END, 1.85))
    x = np.sin(TWO_PI * NOTE["B1"] * T) + 0.25 * np.sin(TWO_PI * 2 * NOTE["B1"] * T)
    return np.stack([x * env, x * env], axis=1)


def reverse_swell():
    """Reverse-style noise swell sucking into the hit at 2.10 s."""
    rng = rng_for(4)

    def mask(f, t):
        f = np.maximum(f, 1.0)
        u = np.clip((t - 1.45) / (T_HIT - 1.45), 0.0, 1.0)
        f_hi = 1800.0 * (9000.0 / 1800.0) ** u
        return hp_mag(f, 500.0, 2) * lp_mag(f, f_hi, 3) * (f / 1000.0) ** -0.3

    mid = stft_shape(rng.standard_normal(N), mask)
    side = stft_shape(rng.standard_normal(N), mask)
    env = np.exp((T - T_HIT) / 0.17) * ramp(T, 1.45, 1.60)
    env *= 1.0 - ramp(T, T_HIT - 0.030, T_HIT - 0.002)
    env[T >= T_HIT] = 0.0
    return ms_to_lr(mid, side, 0.5) * env[:, None]


def letter_tick(i):
    """One letter landing: metallic bar partials + short thud + click."""
    rng = rng_for(100 + i)
    n = int(0.34 * SR)
    t = np.arange(n) / SR
    f0 = NOTE[TICK_NOTES[i]] * 2.0 ** (rng.uniform(-6.0, 6.0) / 1200.0)
    # free-free bar modes (inharmonic -> metallic), plus one detuned "plate" mode
    ratios = [1.0, 2.756, 5.404, 8.933, 1.493]
    amps = [1.0, 0.55, 0.30, 0.14, 0.22]
    taus = [0.070, 0.048, 0.030, 0.018, 0.040]
    metal = np.zeros(n)
    for r, a, tau in zip(ratios, amps, taus):
        fr = f0 * r * (1.0 + rng.uniform(-0.004, 0.004))
        if fr < 18000.0:
            metal += a * np.exp(-t / tau) * np.sin(TWO_PI * fr * t)
    f_thud = 64.0 + (138.0 + 7.0 * i - 64.0) * np.exp(-t / 0.013)
    thud = np.sin(TWO_PI * np.cumsum(f_thud) / SR) * np.exp(-t / 0.042)
    noise = rng.standard_normal(n)
    sos = signal.butter(2, [3000.0, 13000.0], btype="band", fs=SR, output="sos")
    click = signal.sosfilt(sos, noise) * np.exp(-t / 0.0030)
    # the 10th letter lands with the sub impact, which already carries the low end
    thud_level = 0.95 if i < 9 else 0.30
    x = 0.62 * metal + thud_level * thud + 0.55 * click
    return edge_fade(x, a_ms=0.35, r_ms=25.0)


def letter_ticks():
    out = np.zeros((N, 2))
    for i, t0 in enumerate(T_LAND):
        level = db(-5.0 + 5.0 * i / 9.0)                 # crescendo towards the logo
        p = -0.80 + 1.60 * i / 9.0                        # first letter L, last letter R
        place(out, pan(letter_tick(i), p) * level, t0)
    return out


def sub_impact():
    """Deep sub drop ~92 -> 41 Hz (E1), punchy, ~0.6 s decay, plus punch + click."""
    rng = rng_for(5)
    n = int(0.72 * SR)
    t = np.arange(n) / SR
    f = NOTE["E1"] + (92.0 - NOTE["E1"]) * np.exp(-t / 0.055)
    ph = TWO_PI * np.cumsum(f) / SR
    env = (1.0 - np.exp(-t / 0.0012)) * np.exp(-t / 0.165)
    env *= 1.0 - ramp(t, 0.42, 0.70)
    body = np.sin(ph) * env
    f_p = 58.0 + (230.0 - 58.0) * np.exp(-t / 0.017)
    punch = np.sin(TWO_PI * np.cumsum(f_p) / SR) * np.exp(-t / 0.045)
    # body + punch go through one saturator: the punch shapes the attack
    # without stacking peak level, and the odd harmonics make the sub read on
    # small speakers
    core = np.tanh(1.6 * (body + 0.55 * punch)) / np.tanh(1.6)
    core += 0.16 * np.sin(2.0 * ph) * env ** 2
    sos = signal.butter(2, [1500.0, 9000.0], btype="band", fs=SR, output="sos")
    click = signal.sosfilt(sos, rng.standard_normal(n)) * np.exp(-t / 0.004)
    x = core + 0.14 * click
    x = edge_fade(x, a_ms=0.3, r_ms=20.0)
    out = np.zeros((N, 2))
    return place(out, x, T_HIT)


def impact_noise():
    """Low boom texture + bright surf-like wash on the hit."""
    rng = rng_for(6)
    n = int(1.7 * SR)
    t = np.arange(n) / SR

    def boom_mask(f, tt):
        return lp_mag(np.maximum(f, 1.0), 70.0 + 150.0 * np.exp(-tt / 0.15), 3)

    boom = stft_shape(rng.standard_normal(n), boom_mask, 2048) * np.exp(-t / 0.20)

    def wash_mask(f, tt):
        f = np.maximum(f, 1.0)
        fc = 2400.0 + 12000.0 * np.exp(-np.maximum(tt, 0.0) / 0.45)
        return hp_mag(f, 650.0, 2) * lp_mag(f, fc, 2) * (f / 1000.0) ** -0.45

    env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / 0.36)
    mid = stft_shape(rng.standard_normal(n), wash_mask) * env
    side = stft_shape(rng.standard_normal(n), wash_mask) * env
    boom = edge_fade(boom, 0.5, 30.0)
    wash = edge_fade(ms_to_lr(mid, side, 0.55), 0.5, 60.0)
    b = np.zeros((N, 2))
    w = np.zeros((N, 2))
    return place(b, boom, T_HIT), place(w, wash, T_HIT)


def chord_stab():
    """Emaj9 detuned-saw stab through an envelope-swept low-pass: bright on the
    hit, settling into a warm pad that sustains to the fade-out."""
    rng = rng_for(7)
    n = N - int(round(T_HIT * SR))
    t = np.arange(n) / SR
    # bright on the hit, then a slow close through the hold (two time constants)
    fc = 2400.0 + 3800.0 * np.exp(-t / 0.30) + 2400.0 * np.exp(-t / 1.40)
    # (note, level, cutoff scale, voices, detune in cents, stereo spread)
    voicing = [("E2", 0.50, 0.30, 3, 4.0, 0.10), ("E3", 0.90, 1.0, 7, 9.0, 0.35),
               ("B3", 0.85, 1.0, 7, 11.0, 0.45), ("D#4", 0.80, 1.0, 7, 12.0, 0.50),
               ("F#4", 0.80, 1.0, 7, 13.0, 0.50), ("G#4", 0.85, 1.0, 7, 13.0, 0.50),
               ("B4", 0.70, 1.0, 7, 14.0, 0.50), ("E5", 0.42, 1.0, 5, 14.0, 0.50)]
    x = np.zeros((n, 2))
    for name, level, fc_scale, nv, det, spr in voicing:
        x += level * saw_stack(n, NOTE[name], fc * fc_scale, rng, voices=nv,
                               detune=det, spread=spr, res=0.30, order=3)
    env = (0.70 + 0.30 * np.exp(-t / 0.24)) * np.exp(-t / 4.0)
    env *= smooth01(t / 0.004)
    x = x * env[:, None]
    # gentle tape-style saturation: rounds the densest peaks, adds a little warmth
    ref = np.sqrt(np.mean(x[:int(0.3 * SR)] ** 2))
    x = 2.8 * ref * np.tanh(x / (2.8 * ref))
    out = np.zeros((N, 2))
    return place(out, x, T_HIT)


def shimmer():
    """High, slowly beating partials of the chord: the 'shimmer' on top."""
    rng = rng_for(8)
    n = N - int(round(T_HIT * SR))
    t = np.arange(n) / SR
    names = ["E5", "G#5", "B5", "D#6", "F#6", "B6", "E7", "G#7", "B7"]
    x = np.zeros((n, 2))
    for j, name in enumerate(names):
        f = NOTE[name]
        beat = rng.uniform(1.2, 3.0)
        a = np.sin(TWO_PI * (f - beat / 2) * t + rng.uniform(0, TWO_PI))
        b = np.sin(TWO_PI * (f + beat / 2) * t + rng.uniform(0, TWO_PI))
        trem = 1.0 - 0.35 * (0.5 + 0.5 * np.sin(TWO_PI * rng.uniform(4.0, 7.0) * t
                                                + rng.uniform(0, TWO_PI)))
        level = 1.0 / (1.0 + 0.45 * j)
        p = 0.7 * (-1.0) ** j * (0.3 + 0.7 * rng.random())
        x += pan(level * (a + b) * 0.5 * trem, p)
    env = smooth01(t / 0.07) * np.exp(-t / 1.9)
    out = np.zeros((N, 2))
    return place(out, x * env[:, None], T_HIT)


def shine_sweep():
    """Soft high shine following the glint, panned left to right (2.15-2.90 s)."""
    rng = rng_for(9)
    t0, t1 = T_GLINT
    n = int(round((t1 - t0) * SR))
    t = np.arange(n) / SR
    u = t / (t1 - t0)

    def mask(f, tt):
        f = np.maximum(f, 1.0)
        uu = np.clip(tt / (t1 - t0), 0.0, 1.0)
        fcn = 5200.0 * (12500.0 / 5200.0) ** uu
        return np.exp(-0.5 * (np.log2(f / fcn) / 0.33) ** 2)

    air = stft_shape(rng.standard_normal(n), mask, 512)
    fg = NOTE["B6"] * 2.0 ** u                                     # glassy partial, B6 -> B7
    phg = TWO_PI * np.cumsum(fg) / SR
    glass = np.sin(phg) + 0.40 * np.sin(2.0 * phg + 0.7) + 0.18 * np.sin(3.01 * phg)
    env = np.sin(np.pi * u ** 0.8) ** 1.5                          # soft in, soft out
    body = (0.9 * air / (np.sqrt(np.mean(air ** 2)) + 1e-12) * 0.25 + 0.20 * glass) * env
    p = -0.85 + 1.70 * u
    x = pan(body, p)
    # tiny sparkles riding the sweep
    spark_notes = ["E7", "G#7", "B7", "F#7", "C#8", "B7", "E8", "G#7", "C#8", "E8"]
    ts = np.linspace(0.06, 0.66, len(spark_notes)) + rng.uniform(-0.012, 0.012,
                                                                 len(spark_notes))
    ns = int(0.09 * SR)
    tt = np.arange(ns) / SR
    for name, tsp in zip(spark_notes, ts):
        ping = np.sin(TWO_PI * NOTE[name] * tt) * np.exp(-tt / 0.020)
        ping = edge_fade(ping, 2.0, 10.0) * 0.07 * np.sin(np.pi * tsp / (t1 - t0)) ** 0.8
        i0 = int(tsp * SR)
        seg = pan(ping, -0.85 + 1.70 * tsp / (t1 - t0))
        m = min(ns, n - i0)
        x[i0:i0 + m] += seg[:m]
    x = edge_fade(x, 5.0, 20.0)
    out = np.zeros((N, 2))
    return place(out, x, t0)


# --------------------------------------------------------------------------
# Effects
# --------------------------------------------------------------------------
def chorus(x, mix=0.55):
    """Stereo chorus: one slowly modulated delay per side (linear interpolation)."""
    idx = np.arange(len(x), dtype=float)
    t = idx / SR
    base_ms, depth_ms, rate, phase = (13.0, 17.5), (2.3, 2.9), (0.57, 0.73), (0.0, 1.9)
    out = np.empty_like(x)
    for ch in (0, 1):
        d = (base_ms[ch] + depth_ms[ch] * np.sin(TWO_PI * rate[ch] * t + phase[ch]))
        wet = np.interp(idx - d * 1e-3 * SR, idx, x[:, ch], left=0.0)
        out[:, ch] = (x[:, ch] + mix * wet) / (1.0 + 0.6 * mix)
    return out


def reverb_ir(rt60=1.9, length=2.0, predelay=0.022):
    """Synthesized reverb impulse response: decaying noise with frequency-
    dependent decay (highs die faster), built as mid + side so the mono sum
    never cancels."""
    rng = rng_for(10)
    n = int(length * SR)

    def mask(f, t):
        f = np.maximum(f, 1.0)
        rt = rt60 * (0.55 + 0.45 / (1.0 + (f / 3500.0) ** 2)) * (
            0.8 + 0.2 / (1.0 + (180.0 / f) ** 2))
        decay = np.exp(-6.908 * np.maximum(t, 0.0) / rt)
        return decay * hp_mag(f, 220.0, 2) * lp_mag(f, 11000.0, 2)

    mid = stft_shape(rng.standard_normal(n), mask, 512)
    side = stft_shape(rng.standard_normal(n), mask, 512)
    t = np.arange(n) / SR
    build = 1.0 - np.exp(-t / 0.012)                               # diffuse onset
    tail = 1.0 - ramp(t, length - 0.25, length)
    ir = ms_to_lr(mid, side, 0.6) * (build * tail)[:, None]
    ir = np.concatenate([np.zeros((int(predelay * SR), 2)), ir])
    return ir / np.sqrt(np.sum(ir ** 2, axis=0).mean())


def reverb(send, ir):
    wet = np.stack([signal.fftconvolve(send[:, c], ir[:, c])[:N] for c in (0, 1)],
                   axis=1)
    return wet


# --------------------------------------------------------------------------
# Metering / mastering
# --------------------------------------------------------------------------
K_SHELF = ([1.53512485958697, -2.69169618940638, 1.19839281085285],
           [1.0, -1.69065929318241, 0.73248077421585])
K_HP = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def lufs_integrated(x):
    """ITU-R BS.1770-4 integrated loudness (K-weighting, 400 ms / 75 % gating)."""
    y = signal.lfilter(*K_SHELF, x, axis=0)
    y = signal.lfilter(*K_HP, y, axis=0)
    block, hop = int(0.4 * SR), int(0.1 * SR)
    nb = (len(y) - block) // hop + 1
    z = np.array([np.mean(y[i * hop:i * hop + block] ** 2, axis=0).sum()
                  for i in range(nb)])
    loud = -0.691 + 10.0 * np.log10(z + 1e-30)
    keep = loud > -70.0
    rel = -0.691 + 10.0 * np.log10(z[keep].mean()) - 10.0
    keep &= loud > rel
    return -0.691 + 10.0 * np.log10(z[keep].mean())


def true_peak_env(x, os=4):
    """Per-sample, channel-linked inter-sample peak estimate (4x oversampled)."""
    up = signal.resample_poly(x, os, 1, axis=0)
    a = np.abs(up).max(axis=1)[:len(x) * os]
    return a.reshape(len(x), os).max(axis=1)


def true_peak_db(x, os=8):
    return to_db(np.abs(signal.resample_poly(x, os, 1, axis=0)).max())


def limiter(x, ceiling, look_ms=5.0, release_ms=180.0):
    """Look-ahead true-peak limiter: stereo-linked, smooth gain, slow release
    (so it never rides the individual cycles of the sub)."""
    req = np.minimum(1.0, ceiling / np.maximum(true_peak_env(x), 1e-12))
    look = max(int(look_ms * 1e-3 * SR), 2)
    gmin = minimum_filter1d(req, size=2 * look + 1, mode="nearest")
    a = np.exp(-1.0 / (release_ms * 1e-3 * SR))
    g = np.empty(len(gmin))
    cur = 1.0
    for i, m in enumerate(gmin.tolist()):
        cur = 1.0 - (1.0 - cur) * a
        if cur > m:
            cur = m
        g[i] = cur
    g = uniform_filter1d(g, size=look, mode="nearest")
    g = uniform_filter1d(g, size=look, mode="nearest")
    return x * g[:, None], g


def shift_frames(x, frames):
    """Slide the whole mix by a whole number of picture frames (zero filled)."""
    k = int(round(frames * SR / FPS))
    if k == 0:
        return x
    y = np.zeros_like(x)
    if k > 0:
        y[k:] = x[:-k]
    else:
        y[:k] = x[-k:]
    return y


def final_fades(x, offset_s=0.0):
    """Fade to digital silence over the picture fade-out; last ms are exact zeros."""
    t_end = min(DUR, T_FADE_OUT[1] + offset_s) - END_ZERO_MS * 1e-3
    g = 1.0 - ramp(T, min(T_FADE_OUT[0] + offset_s, t_end - 0.2), t_end)
    g[T >= t_end] = 0.0
    g *= ramp(T, 0.0, 0.004)                                       # first sample = 0
    return x * g[:, None]


def master(mix, offset_s=0.0):
    sos = signal.butter(2, 22.0, btype="high", fs=SR, output="sos")   # DC / infrasonic
    mix = signal.sosfilt(sos, mix, axis=0)
    mix = final_fades(mix, offset_s)
    gain = db(TARGET_LUFS - lufs_integrated(mix))
    ceiling = db(CEILING_DBTP)
    y, g = mix, np.ones(N)
    for _ in range(12):
        y, g = limiter(mix * gain, ceiling)
        y = final_fades(y, offset_s)
        err = TARGET_LUFS - lufs_integrated(y)
        if abs(err) < 0.005:
            break
        gain *= db(err)
    return y, g, gain, mix


def write_wav24(path, x):
    q = np.clip(np.round(x * 8388607.0), -8388608, 8388607).astype("<i4")
    raw = np.frombuffer(q.tobytes(), dtype=np.uint8).reshape(-1, 4)[:, :3].tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(SR)
        w.writeframes(raw)
    return q


# --------------------------------------------------------------------------
# Mix
# --------------------------------------------------------------------------
def build():
    s = {}
    s["bed"] = set_rms(ocean_bed(), -37.0, 0.5, 1.2)
    s["riser_noise"] = set_rms(riser_noise(), -26.0, 1.18, 1.30)
    s["riser_tone"] = set_rms(riser_tone(), -24.0, 1.18, 1.30)
    s["riser_rumble"] = set_peak(riser_rumble(), -26.0)
    s["swell"] = set_rms(reverse_swell(), -30.0, 1.98, 2.07)
    s["ticks"] = set_peak(letter_ticks(), -3.5)
    s["sub"] = set_peak(sub_impact(), -9.0)
    boom, wash = impact_noise()
    s["boom"] = set_rms(boom, -26.0, 2.10, 2.30)
    s["wash"] = set_rms(wash, -25.0, 2.10, 2.40)
    s["chord"] = set_rms(chorus(chord_stab()), -16.0, 2.12, 2.50)
    s["shimmer"] = set_rms(chorus(shimmer(), mix=0.4), -26.0, 2.30, 2.90)
    s["shine"] = set_rms(shine_sweep(), -29.0, 2.30, 2.75)

    # the sub "pushes" the chord for the first ~150 ms (designed, musical
    # side-chain) instead of leaving that job to the master limiter
    duck = 1.0 - 0.30 * np.exp(-np.maximum(T - T_HIT, 0.0) / 0.11) * (T >= T_HIT)
    for k in ("chord", "wash"):
        s[k] = s[k] * duck[:, None]

    send = (0.55 * s["chord"] + 1.3 * s["shimmer"] + 0.22 * s["ticks"]
            + 0.9 * s["shine"] + 0.30 * s["wash"] + 0.18 * s["riser_tone"])
    wet = reverb(send, reverb_ir())
    s["reverb"] = wet * db(-13.5)

    mix = np.zeros((N, 2))
    for v in s.values():
        mix += v
    return mix, s


def main(argv):
    here = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(here, "intro_audio.wav")
    stems_dir = None
    frame_offset = 0
    args = list(argv[1:])
    while args:
        a = args.pop(0)
        if a == "--stems":
            stems_dir = args.pop(0)
        elif a == "--frame-offset":
            frame_offset = int(args.pop(0))
        elif a in ("-h", "--help"):
            print(__doc__)
            return
        else:
            out_path = a

    mix, stems = build()
    if frame_offset:
        mix = shift_frames(mix, frame_offset)
        stems = {k: shift_frames(v, frame_offset) for k, v in stems.items()}
    y, g, gain, premaster = master(mix, frame_offset / FPS)
    q = write_wav24(out_path, y)

    if stems_dir:
        os.makedirs(stems_dir, exist_ok=True)
        scale = np.abs(y).max() / max(np.abs(mix).max(), 1e-12)
        for name, v in stems.items():
            write_wav24(os.path.join(stems_dir, name + ".wav"), np.clip(v * scale, -1, 1))

    yq = q / 8388607.0
    mono = yq.sum(axis=1, keepdims=True) * 0.5
    corr = float(np.corrcoef(yq[:, 0], yq[:, 1])[0, 1])
    print("wrote            :", out_path)
    print("samples / rate   : %d @ %d Hz, 2 ch, 24-bit (%.6f s)" % (len(q), SR, len(q) / SR))
    print("integrated       : %.2f LUFS (BS.1770-4, own meter)" % lufs_integrated(yq))
    print("true peak        : %.2f dBTP (8x oversampled)" % true_peak_db(yq))
    print("sample peak      : %.2f dBFS" % to_db(np.abs(yq).max()))
    print("master gain      : %+.2f dB (pre-limiter true peak %+.2f dBTP)" % (
        to_db(gain), true_peak_db(premaster * gain)))
    print("limiter max GR   : %.2f dB" % (-to_db(g.min())))
    act = np.nonzero(g < db(-0.5))[0]
    if len(act):
        gr50 = [-to_db(g[i:i + 2400].min()) for i in range(0, N, 2400)]
        print("limiter GR>0.5dB : %.3f-%.3f s (%.0f ms total); per 50 ms: %s" % (
            act[0] / SR, act[-1] / SR, len(act) / SR * 1000,
            " ".join("%.2f:%.1f" % (i * 0.05, v) for i, v in enumerate(gr50) if v > 0.5)))
    print("DC offset L / R  : %.2e / %.2e" % (yq[:, 0].mean(), yq[:, 1].mean()))
    print("L/R correlation  : %+.3f" % corr)
    print("mono fold-down   : %.2f LUFS (L+R)/2 as dual mono" %
          lufs_integrated(np.repeat(mono, 2, axis=1)))
    print("first / last smp : %s / %s   trailing zero samples: %d" % (
        q[0].tolist(), q[-1].tolist(),
        len(q) - 1 - int(np.max(np.nonzero(np.abs(q).sum(axis=1))[0]))))
    print("frame offset     : %+d frame(s)" % frame_offset)
    print("letter landings  :", ", ".join("%.4f" % (t + frame_offset / FPS) for t in T_LAND))


if __name__ == "__main__":
    main(sys.argv)
