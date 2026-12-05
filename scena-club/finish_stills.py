"""Finishing pass for the Blender stills: grade, slight lens colour fringing, vignette, sharpen, fine grain;
exports banner / avatar / watermark plus check images.   finish_stills.py banner.png avatar.png outdir [sat] [con]"""
import sys, cv2, numpy as np
src_banner, src_avatar, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
SAT = float(sys.argv[4]) if len(sys.argv) > 4 else 1.06
CON = float(sys.argv[5]) if len(sys.argv) > 5 else 0.10
rng = np.random.default_rng(7)

def load(p):
    im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 4: im = im[:, :, :3]
    return im.astype(np.float32) / (65535.0 if im.dtype == np.uint16 else 255.0)

def fringe(im, k=0.0011):
    """Radial chromatic aberration: red slightly larger, blue slightly smaller (0 at the centre, ~1.5 px in the corners)."""
    h, w = im.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out = im.copy()
    for ch, s in ((2, 1.0 + k), (0, 1.0 - k)):                       # BGR: 2 = red, 0 = blue
        mx = (xx - w / 2) / s + w / 2; my = (yy - h / 2) / s + h / 2
        out[:, :, ch] = cv2.remap(im[:, :, ch], mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    return out

def finish(im, vig=0.14, sharp=0.3, grain=0.006, sat=SAT, con=CON):
    h, w = im.shape[:2]
    im = fringe(im)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / np.sqrt(2)
    im = im * (1 - vig * np.clip(r, 0, 1) ** 2.2)[..., None]
    luma = (im @ np.array([0.0722, 0.7152, 0.2126], np.float32))[..., None]
    im = np.clip(luma + (im - luma) * sat, 0, 1)
    im = im + con * (im * im * (3 - 2 * im) - im)
    blur = cv2.GaussianBlur(im, (0, 0), 1.0)
    im = im + sharp * (im - blur)
    im = im + rng.normal(0, grain, im.shape[:2]).astype(np.float32)[..., None]
    return np.clip(im, 0, 1)

def to8(im):
    return (im * 255 + rng.uniform(0, 1, im.shape).astype(np.float32)).clip(0, 255).astype(np.uint8)

b = finish(load(src_banner)); H, W = b.shape[:2]
assert abs(W / H - 16 / 9) < 0.01, (W, H)
b8 = to8(b)
cv2.imwrite(f"{outdir}/GlitchClub_banner_{W}x{H}.jpg", b8, [cv2.IMWRITE_JPEG_QUALITY, 95, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
cv2.imwrite(f"{outdir}/GlitchClub_banner_2048x1152.jpg", cv2.resize(b8, (2048, 1152), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])
k = W / 2048.0
x0, x1, y0, y1 = [int(round(v * k)) for v in (406, 1641, 407, 745)]
chk = b8.copy(); cv2.rectangle(chk, (x0, y0), (x1, y1), (0, 255, 0), 4); cv2.rectangle(chk, (0, y0), (W - 1, y1), (0, 255, 255), 2)
cv2.imwrite(f"{outdir}/_check_banner_safe.jpg", cv2.resize(chk, (1280, 720), interpolation=cv2.INTER_AREA))
cv2.imwrite(f"{outdir}/_check_banner_desktop_strip.jpg", cv2.resize(b8[y0:y1], (1600, int(1600 * (y1 - y0) / W)), interpolation=cv2.INTER_AREA))
cv2.imwrite(f"{outdir}/_check_banner_mobile.jpg", b8[y0:y1, x0:x1])
cv2.imwrite(f"{outdir}/_check_banner_logo_100pct.jpg", b8[int(H*0.36):int(H*0.66), int(W*0.20):int(W*0.80)], [cv2.IMWRITE_JPEG_QUALITY, 95])

a = finish(load(src_avatar), vig=0.08)
a = cv2.resize(a, (800, 800), interpolation=cv2.INTER_AREA if a.shape[0] > 800 else cv2.INTER_LANCZOS4)
a8 = to8(np.clip(a, 0, 1))
cv2.imwrite(f"{outdir}/GlitchClub_avatar_800.png", a8)
small = cv2.resize(a8, (300, 300), interpolation=cv2.INTER_AREA)
mask = np.zeros((300, 300), np.uint8); cv2.circle(mask, (150, 150), 149, 255, -1, cv2.LINE_AA)
cv2.imwrite(f"{outdir}/GlitchClub_filigrana_150.png", cv2.resize(np.dstack([small, mask]), (150, 150), interpolation=cv2.INTER_AREA))
big = cv2.resize(a8, (400, 400), interpolation=cv2.INTER_AREA); m = np.zeros((400, 400), np.uint8); cv2.circle(m, (200, 200), 199, 255, -1, cv2.LINE_AA)
circ = np.where(m[..., None] > 0, big, 255).astype(np.uint8)
tiny = cv2.resize(cv2.resize(a8, (48, 48), interpolation=cv2.INTER_AREA), (192, 192), interpolation=cv2.INTER_NEAREST)
canvas = np.full((400, 620, 3), 255, np.uint8); canvas[:, :400] = circ; canvas[104:296, 420:612] = tiny
cv2.imwrite(f"{outdir}/_check_avatar.jpg", canvas)
print("banner", W, H, "done")
