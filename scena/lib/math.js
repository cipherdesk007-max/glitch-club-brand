// Pure helpers for time-based animation. No dependencies, so they can be unit-tested in Node.
//
// Rule of thumb: every animated value in a scene is a pure function of time t (seconds).
// That is what makes frame-by-frame rendering deterministic.

export const clamp = (x, min, max) => (min <= max ? Math.min(max, Math.max(min, x)) : Math.min(min, Math.max(max, x)));
export const clamp01 = (x) => clamp(x, 0, 1);
export const lerp = (a, b, t) => a + (b - a) * t;

/** Linearly maps x from [inMin, inMax] to [outMin, outMax], clamped to the target range. */
export const remap = (x, inMin, inMax, outMin, outMax) =>
  (inMax === inMin ? outMin : lerp(outMin, outMax, clamp01((x - inMin) / (inMax - inMin))));

/** Hermite smoothstep from edge0 to edge1, clamped to 0..1. */
export const smoothstep = (edge0, edge1, x) => {
  if (edge1 === edge0) return x >= edge0 ? 1 : 0;
  const t = clamp01((x - edge0) / (edge1 - edge0));
  return t * t * (3 - 2 * t);
};

/** Easing functions: take progress 0..1, return eased progress 0..1 (outBack/outElastic overshoot on purpose). */
export const ease = {
  linear: (t) => t,
  inOutSine: (t) => -(Math.cos(Math.PI * t) - 1) / 2,
  inOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
  outCubic: (t) => 1 - Math.pow(1 - t, 3),
  inCubic: (t) => t * t * t,
  outExpo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
  inOutExpo: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t < 0.5 ? Math.pow(2, 20 * t - 10) / 2 : (2 - Math.pow(2, -20 * t + 10)) / 2),
  outBack: (t) => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); },
  outElastic: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1),
};

/**
 * Eased progress of a segment: 0 before `start`, 1 after `start + dur`, eased in between.
 *   scale.setScalar(seg(t, 0.5, 1.2, ease.outBack))   // pops in between 0.5s and 1.7s
 */
export const seg = (t, start, dur, fn = ease.inOutCubic) =>
  fn(dur <= 0 ? (t >= start ? 1 : 0) : clamp01((t - start) / dur));

const cloneValue = (v) => (Array.isArray(v) ? [...v] : v);

/**
 * Value at time t from keyframes [[time, value], ...] (times ascending), eased between neighbours.
 * `value` is a number or an array of numbers (e.g. a position [x, y, z]); arrays return a new array.
 * Holds the first/last value outside the range.
 */
export function keys(frames, t, fn = ease.inOutCubic) {
  if (!Array.isArray(frames) || frames.length === 0) {
    throw new Error('keys() requires at least one keyframe');
  }
  if (t <= frames[0][0]) return cloneValue(frames[0][1]);
  const last = frames[frames.length - 1];
  if (t >= last[0]) return cloneValue(last[1]);
  let i = 0;
  while (i < frames.length - 2 && t > frames[i + 1][0]) i++;
  const [t0, v0] = frames[i], [t1, v1] = frames[i + 1];
  const span = t1 - t0;
  const k = span <= 0 ? 1 : fn((t - t0) / span);
  return Array.isArray(v0) ? v0.map((a, j) => lerp(a, v1[j], k)) : lerp(v0, v1, k);
}

/** Seeded random generator (mulberry32): same seed, same sequence, on every machine. Never use Math.random() in a scene. */
export function rng(seed = 1) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Loudness of the soundtrack at time t, when the video is rendered with `--audio track.mp3`.
 * render.mjs injects window.__audio = { rate, rms, low, mid, high } (60 samples/s, each 0..1) before the page loads.
 * Returns zeros without audio, so the same scene still renders silently. Pure function of t, like everything else.
 *   const { low } = audio(t);  mesh.scale.setScalar(1 + low * 0.25);   // pulse on the bass
 */
export function audio(t) {
  const A = typeof window !== 'undefined' ? window.__audio : null;
  if (!A || !A.rms.length) return { rms: 0, low: 0, mid: 0, high: 0 };
  const x = Math.max(0, t) * A.rate, i = Math.min(A.rms.length - 1, Math.floor(x)), j = Math.min(A.rms.length - 1, i + 1), f = x - Math.floor(x);
  const at = (k) => lerp(A[k][i], A[k][j], f);
  return { rms: at('rms'), low: at('low'), mid: at('mid'), high: at('high') };
}
