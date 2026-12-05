#!/usr/bin/env python3
"""
Glitch Club intro - sound for "the neon sign switches on" (48 kHz stereo 24-bit).

  python3 make_intro_audio_neon.py [out.wav]                                   4.000 s (120 frames)
  GC_DUR=5.5 GC_FADE0=4.9333 python3 make_intro_audio_neon.py out.wav         5.500 s (165 frames, fade from frame 149)
  ... GC_GLITCH_T=3.9667                                                       + the word "Glitch" stutters at frame 120

Builds on make_intro_audio.py (same folder): keeps its riser, sub impact, synthwave chord, shimmer, reverb and
mastering chain, and swaps the "letters slam down" ticks for neon ignitions:

  0.63-1.40 s  quiet electrical stutters while single tubes struggle (panned to their letter)
  1.23-1.47 s  unstable transformer buzz
  1.50-2.10 s  ten ignitions, one every 2 frames, left to right: zap + glassy tink + second "catch"
  2.10 s       the hit: power-on surge on top of the sub drop and the chord
  2.10-3.60 s  steady neon hum under the chord, glint sweep 2.15-2.90 s (from the original)

Everything is synthesised here (numpy/scipy), fixed seeds.   python3 make_intro_audio_neon.py [out.wav]
"""
import os, sys
import numpy as np
from scipy import signal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_intro_audio as M

DUR = float(os.environ.get("GC_DUR", M.DUR))                  # longer picture = longer hold after the hit
if abs(DUR - M.DUR) > 1e-9:
    M.DUR = DUR
    M.N = int(round(M.SR * DUR))
    M.T = np.arange(M.N) / M.SR
    M.T_FADE_OUT = (float(os.environ.get("GC_FADE0", DUR - 0.40)), DUR)
GLITCH_T = float(os.environ.get("GC_GLITCH_T", 0.0))          # 0 = no glitch
SR, N, T, TWO_PI = M.SR, M.N, M.T, 2.0 * np.pi
M.CEILING_DBTP = -1.8        # extra headroom: the AAC encode overshoots by about 0.4 dB


def zap(dur, rng, f_am=100.0, lo=1500.0, hi=9000.0, bits=6):
    """Electrical crackle: band noise chopped at mains rate, with sample-and-hold grit."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = signal.sosfilt(signal.butter(2, [lo, hi], btype="band", fs=SR, output="sos"), rng.standard_normal(n))
    am = 0.5 + 0.5 * signal.square(TWO_PI * f_am * t + rng.uniform(0, TWO_PI), duty=0.35)
    am = signal.sosfilt(signal.butter(1, 3000.0, fs=SR, output="sos"), am)
    x = x * am
    hold = max(1, int(SR / 11000))
    x = 0.6 * x + 0.4 * np.repeat(x[::hold], hold)[:n]
    q = 2.0 ** bits
    x = np.round(x / max(np.abs(x).max(), 1e-9) * q) / q
    return M.edge_fade(x, a_ms=0.3, r_ms=8.0)


def tink(f0, rng, dur=0.22):
    """Glass tube 'tink': a few inharmonic partials with fast decays."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.zeros(n)
    for r, a, tau in ((1.0, 1.0, 0.045), (2.41, 0.5, 0.030), (3.87, 0.3, 0.020), (5.93, 0.18, 0.012)):
        f = f0 * r * (1.0 + rng.uniform(-0.003, 0.003))
        if f < 17000.0:
            x += a * np.exp(-t / tau) * np.sin(TWO_PI * f * t)
    return M.edge_fade(x, a_ms=0.2, r_ms=20.0)


def buzz(dur, f0, rng, nharm=28, tilt=0.8):
    """Transformer / tube buzz: harmonics of the mains frequency."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.zeros(n)
    for k in range(1, nharm + 1):
        if f0 * k < 9000.0:
            x += np.sin(TWO_PI * f0 * k * t + rng.uniform(0, TWO_PI)) / (k ** tilt)
    return x


def neon_tick(i):
    rng = M.rng_for(300 + i)
    f0 = M.NOTE[M.TICK_NOTES[i]] * 2.0
    n = int(0.32 * SR); t = np.arange(n) / SR
    x = np.zeros(n)
    z1 = zap(0.045, rng, f_am=100.0 + rng.uniform(-6, 6)); x[:len(z1)] += 0.9 * z1
    tk = tink(f0, rng); x[:len(tk)] += 0.55 * tk
    k = int(0.100 * SR)                                    # the tube dips and catches again 3 frames later
    z2 = zap(0.030, rng, f_am=120.0); x[k:k + len(z2)] += 0.5 * z2
    tk2 = tink(f0 * 1.5, rng, 0.16) * 0.28; m = min(len(tk2), n - k); x[k:k + m] += tk2[:m]
    x += (0.40 if i < 9 else 0.15) * np.sin(TWO_PI * (88.0 + 4.0 * i) * t) * np.exp(-t / 0.032)   # transformer thump
    return M.edge_fade(x, a_ms=0.3, r_ms=25.0)


def neon_ticks():
    out = np.zeros((N, 2))
    for i, t0 in enumerate(M.T_LAND):
        p = -0.80 + 1.60 * i / 9.0
        M.place(out, M.pan(neon_tick(i), p) * M.db(-5.0 + 5.0 * i / 9.0), t0)
    return out


def pre_flickers():
    out = np.zeros((N, 2))
    events = [(3, 0.633, 0.067), (7, 0.967, 0.040), (0, 1.167, 0.040), (5, 1.300, 0.030), (8, 1.367, 0.030), (1, 1.400, 0.030)]
    for j, (letter, t0, dur) in enumerate(events):
        rng = M.rng_for(400 + j)
        x = zap(dur, rng, f_am=100.0, lo=1200.0, hi=7000.0, bits=5)
        x = x + 0.35 * np.pad(tink(M.NOTE[M.TICK_NOTES[letter]] * 2.0, rng, 0.08), (0, max(0, len(x) - int(0.08 * SR))))[:len(x)]
        M.place(out, M.pan(x, -0.80 + 1.60 * letter / 9.0), t0)
    return out


def unstable_buzz():
    rng = M.rng_for(450)
    t0, t1 = 1.23, 1.47
    x = buzz(t1 - t0, 100.0, rng)
    n = len(x); t = np.arange(n) / SR
    gate = (signal.sosfilt(signal.butter(1, 30.0, fs=SR, output="sos"), rng.standard_normal(n)) > 0.0).astype(float)
    gate = signal.sosfilt(signal.butter(1, 400.0, fs=SR, output="sos"), gate)
    x = M.edge_fade(x * (0.25 + 0.75 * gate) * (t / (t1 - t0)) ** 1.5, a_ms=5.0, r_ms=15.0)
    out = np.zeros((N, 2)); M.place(out, M.pan(x, -0.2), t0)
    return out


def power_surge():
    rng = M.rng_for(460)
    dur = 0.34; n = int(dur * SR); t = np.arange(n) / SR
    x = buzz(dur, 50.0, rng, nharm=60, tilt=0.7) * np.exp(-t / 0.085)
    spark = zap(0.022, rng, f_am=300.0, lo=2500.0, hi=15000.0, bits=7)
    x[:len(spark)] += 2.2 * spark * np.abs(x).max() / max(np.abs(spark).max(), 1e-9) * 0.5
    x = M.edge_fade(x, a_ms=0.3, r_ms=30.0)
    out = np.zeros((N, 2)); M.place(out, M.ms_to_lr(x * 0.5, signal.sosfilt(signal.butter(2, 800.0, btype="high", fs=SR, output="sos"), x) * 0.5, 0.35), M.T_HIT)
    return out


def neon_hum():
    rng = M.rng_for(470)
    t0 = M.T_HIT
    n = N - int(t0 * SR); t = np.arange(n) / SR
    chans = []
    for c in range(2):
        x = np.zeros(n)
        for k, a in ((1, 1.0), (2, 0.55), (3, 0.42), (4, 0.2), (5, 0.16), (6, 0.08)):
            x += a * (1.0 + (0.12 if c else -0.12) * ((k % 2) * 2 - 1)) * np.sin(TWO_PI * 100.0 * k * t + rng.uniform(0, TWO_PI) * 0.15 + k)
        chans.append(x)
    hiss = signal.sosfilt(signal.butter(2, [6000.0, 11000.0], btype="band", fs=SR, output="sos"), rng.standard_normal(n))
    hiss *= 0.5 + 0.5 * np.sin(TWO_PI * 100.0 * t) ** 2
    x = np.stack([chans[0] + 0.25 * hiss, chans[1] + 0.25 * hiss], axis=1) * M.ramp(t, 0.0, 0.18)[:, None]
    out = np.zeros((N, 2)); M.place(out, x, t0)
    return out


def glitch_fx(t0):
    """The word "Glitch" stutters: three chopped crackles (frames 0, 1, 3), one frame of nothing, then the tubes
    catch again on frame 4 with a zap + tink + transformer thump. Panned over the left half, where the word is."""
    out = np.zeros((N, 2))
    for k, (df, dur, p, g, fam) in enumerate(((0, 0.030, -0.70, 1.00, 140.0), (1, 0.026, -0.15, 0.80, 190.0),
                                              (3, 0.024, -0.45, 0.70, 240.0))):
        x = zap(dur, M.rng_for(480 + k), f_am=fam, lo=1800.0, hi=10000.0, bits=4)
        M.place(out, M.pan(x, p) * g, t0 + df / 30.0)
    rng = M.rng_for(485)
    n = int(0.30 * SR); t = np.arange(n) / SR
    x = np.zeros(n)
    z = zap(0.040, rng, f_am=100.0); x[:len(z)] += 0.85 * z
    for name, a in (("E6", 0.50), ("B6", 0.30)):
        tk = tink(M.NOTE[name], rng, 0.20); x[:len(tk)] += a * tk
    x += 0.40 * np.sin(TWO_PI * 92.0 * t) * np.exp(-t / 0.034)
    M.place(out, M.pan(M.edge_fade(x, a_ms=0.3, r_ms=25.0), -0.40) * 1.15, t0 + 4 / 30.0)
    return out


def build():
    s = {}
    s["bed"] = M.set_rms(M.ocean_bed(), -43.0, 0.5, 1.2)
    s["riser_noise"] = M.set_rms(M.riser_noise(), -31.0, 1.18, 1.30)
    s["riser_tone"] = M.set_rms(M.riser_tone(), -27.5, 1.18, 1.30)
    s["riser_rumble"] = M.set_peak(M.riser_rumble(), -26.0)
    s["swell"] = M.set_rms(M.reverse_swell(), -31.0, 1.98, 2.07)
    s["pre"] = M.set_peak(pre_flickers(), -19.0)
    s["unstable"] = M.set_rms(unstable_buzz(), -34.0, 1.35, 1.46)
    s["ticks"] = M.set_peak(neon_ticks(), -6.0)
    s["sub"] = M.set_peak(M.sub_impact(), -9.0)
    boom, wash = M.impact_noise()
    s["boom"] = M.set_rms(boom, -27.0, 2.10, 2.30)
    s["wash"] = M.set_rms(wash, -26.0, 2.10, 2.40)
    s["surge"] = M.set_peak(power_surge(), -8.5)
    s["chord"] = M.set_rms(M.chorus(M.chord_stab()), -16.0, 2.12, 2.50)
    s["shimmer"] = M.set_rms(M.chorus(M.shimmer(), mix=0.4), -26.0, 2.30, 2.90)
    s["shine"] = M.set_rms(M.shine_sweep(), -28.0, 2.30, 2.75)
    s["hum"] = M.set_rms(neon_hum(), -39.0, 2.6, 3.4)
    duck = 1.0 - 0.30 * np.exp(-np.maximum(T - M.T_HIT, 0.0) / 0.11) * (T >= M.T_HIT)
    for k in ("chord", "wash"):
        s[k] = s[k] * duck[:, None]
    send = (0.55 * s["chord"] + 1.3 * s["shimmer"] + 0.30 * s["ticks"] + 0.9 * s["shine"] + 0.30 * s["wash"]
            + 0.18 * s["riser_tone"] + 0.5 * s["pre"] + 0.15 * s["surge"])
    if GLITCH_T > 0.0:
        s["glitch"] = M.set_peak(glitch_fx(GLITCH_T), -11.0)
        # the sign loses power for a moment: hum and pad dip while the word is dark (frames 0-3), back on the catch
        dip = 1.0 - 0.55 * M.ramp(T, GLITCH_T, GLITCH_T + 0.012) * (1.0 - M.ramp(T, GLITCH_T + 4 / 30.0 - 0.006, GLITCH_T + 4 / 30.0 + 0.010))
        for k in ("hum", "chord", "shimmer"):
            s[k] = s[k] * dip[:, None]
        send = send + 0.35 * s["glitch"]
    s["reverb"] = M.reverb(send, M.reverb_ir()) * M.db(-13.5)
    mix = np.zeros((N, 2))
    for v in s.values():
        mix += v
    return mix, s


def main(argv):
    out_path = argv[1] if len(argv) > 1 else os.path.join(HERE, "intro_audio_neon.wav")
    mix, stems = build()
    y, g, gain, premaster = M.master(mix, 0.0)
    q = M.write_wav24(out_path, y)
    yq = q / 8388607.0
    mono = yq.sum(axis=1, keepdims=True) * 0.5
    print("wrote          :", out_path)
    print("samples        : %d @ %d Hz (%.6f s)" % (len(q), SR, len(q) / SR))
    print("integrated     : %.2f LUFS" % M.lufs_integrated(yq))
    print("true peak      : %.2f dBTP" % M.true_peak_db(yq))
    print("limiter max GR : %.2f dB" % (-M.to_db(g.min())))
    print("DC L/R         : %.1e / %.1e" % (yq[:, 0].mean(), yq[:, 1].mean()))
    print("L/R correlation: %+.3f | mono fold-down %.2f LUFS" % (float(np.corrcoef(yq[:, 0], yq[:, 1])[0, 1]),
                                                               M.lufs_integrated(np.repeat(mono, 2, axis=1))))
    print("first/last     :", q[0].tolist(), q[-1].tolist())
    # per-stem peak levels and the 50 ms RMS envelope of the master, to check the events against the timeline
    for k, v in stems.items():
        print("  stem %-12s peak %6.1f dB" % (k, M.to_db(np.abs(v).max())))
    env = [M.to_db(np.sqrt(np.mean(yq[i:i + 2400] ** 2))) for i in range(0, N, 2400)]
    print("RMS per 50 ms  :", " ".join("%.0f" % e for e in env))


if __name__ == "__main__":
    main(sys.argv)
