#!/usr/bin/env bash
# assemble_intro.sh - Glitch Club logo intro: PNG frame sequence + WAV -> MP4
#
#   bash assemble_intro.sh <frames_dir> <output.mp4> [audio.wav] [vertical]
#
#   frames_dir  frame_0001.png ... frame_0120.png (8- or 16-bit RGB PNG,
#               1920x1080, sRGB display-referred)
#   output.mp4  H.264 High, yuv420p, 30 fps, CRF 16, preset slow, BT.709 (tv range)
#               + AAC 256 kb/s 48 kHz stereo, faststart, audio cut/padded to the
#               exact length of the picture (120 frames = 4.000 s).
#               Extras on top of the brief: closed GOP of 15 with 2 B-frames
#               (YouTube's upload recommendation) and AAC noise-substitution /
#               intensity-stereo switched off (not needed at 256 kb/s).
#   audio.wav   optional; default: intro_audio.wav next to this script
#   vertical    optional 4th argument: 1080x1920 version for YouTube Shorts
#               (16:9 picture 1080 wide, centred, over a blurred + darkened
#               fill made from the same frame)
#
#   "vertical" may also be given as the 3rd argument to keep the default audio,
#   and "" as the 3rd argument also means the default audio.
#
# Environment overrides (rarely needed):
#   EXPECTED_FRAMES=120     frame count the intro must have (0 = accept any)
#   EXPECTED_SIZE=1920x1080 frame size the sequence must have ("any" = accept any)
#   BG_BLUR=40              vertical mode: gaussian sigma of the fill, in pixels
#   BG_DARKEN=0.40          vertical mode: brightness of the fill (1 = unchanged)
set -euo pipefail

FPS=30
AUDIO_RATE=48000
EXPECTED_FRAMES="${EXPECTED_FRAMES:-120}"
EXPECTED_SIZE="${EXPECTED_SIZE:-1920x1080}"
BG_BLUR="${BG_BLUR:-40}"
BG_DARKEN="${BG_DARKEN:-0.40}"
V_W=1080
V_H=1920

die() { echo "ERROR: $*" >&2; exit 1; }
usage() { sed -n '2,21p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; }

if [ $# -lt 2 ] || [ $# -gt 4 ]; then usage; exit 2; fi
command -v ffmpeg >/dev/null 2>&1 || die "ffmpeg not found in PATH"
command -v ffprobe >/dev/null 2>&1 || die "ffprobe not found in PATH"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMES_DIR="${1%/}"
OUT="$2"
AUDIO="${3:-}"
MODE="${4:-}"
if [ "$AUDIO" = "vertical" ] && [ -z "$MODE" ]; then AUDIO=""; MODE="vertical"; fi
[ -n "$AUDIO" ] || AUDIO="$HERE/intro_audio.wav"
case "$MODE" in
  ""|horizontal|normal) MODE="normal" ;;
  vertical) ;;
  *) die "unknown 4th argument '$MODE' (the only option is: vertical)" ;;
esac

[ -d "$FRAMES_DIR" ] || die "frames directory not found: $FRAMES_DIR"
[ -f "$AUDIO" ] || die "audio file not found: $AUDIO"
OUT_DIR="$(dirname "$OUT")"
[ -d "$OUT_DIR" ] || die "output directory does not exist: $OUT_DIR"

# ---------------------------------------------------------------- frame checks
# what ls finds ...
LS_COUNT="$(ls -1 "$FRAMES_DIR" | grep -c -E '^frame_[0-9]+\.png$' || true)"
[ "$LS_COUNT" -gt 0 ] || die "no frame_NNNN.png files in $FRAMES_DIR"
# ... must be exactly the run that is contiguous from frame_0001.png
N=0
while [ -f "$FRAMES_DIR/$(printf 'frame_%04d.png' $((N + 1)))" ]; do N=$((N + 1)); done
[ "$N" -gt 0 ] || die "frame_0001.png is missing in $FRAMES_DIR (the sequence must start at 0001; ls finds $LS_COUNT frame_*.png files)"
if [ "$N" -ne "$LS_COUNT" ]; then
  die "frame sequence is not contiguous: ls finds $LS_COUNT frame_*.png files in $FRAMES_DIR, but only $N are contiguous from frame_0001.png (first missing: $(printf 'frame_%04d.png' $((N + 1)))). Re-render the missing frames or remove the strays."
fi
if [ "$EXPECTED_FRAMES" != "0" ] && [ "$N" -ne "$EXPECTED_FRAMES" ]; then
  die "found $N contiguous frames, expected $EXPECTED_FRAMES ($(awk -v n="$EXPECTED_FRAMES" -v f="$FPS" 'BEGIN{printf "%.3f", n/f}') s at $FPS fps). Finish the render, or run with EXPECTED_FRAMES=$N (or 0) if this length is intended."
fi
EMPTY="$(find "$FRAMES_DIR" -maxdepth 1 -name 'frame_*.png' -size 0 | sort | head -n 1)"
[ -z "$EMPTY" ] || die "empty (0-byte) frame: $EMPTY - the render is not finished"

frame_size() {
  ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x "$1" 2>/dev/null || true
}
SIZE_FIRST="$(frame_size "$FRAMES_DIR/frame_0001.png")"
SIZE_LAST="$(frame_size "$FRAMES_DIR/$(printf 'frame_%04d.png' "$N")")"
[ -n "$SIZE_FIRST" ] || die "cannot read $FRAMES_DIR/frame_0001.png (not a valid PNG?)"
[ -n "$SIZE_LAST" ] || die "cannot read $FRAMES_DIR/$(printf 'frame_%04d.png' "$N") (not a valid PNG?)"
[ "$SIZE_FIRST" = "$SIZE_LAST" ] || die "frame size changes inside the sequence: first is $SIZE_FIRST, last is $SIZE_LAST"
if [ "$EXPECTED_SIZE" != "any" ] && [ "$SIZE_FIRST" != "$EXPECTED_SIZE" ]; then
  die "frames are $SIZE_FIRST, expected $EXPECTED_SIZE. Render at full size, or run with EXPECTED_SIZE=any."
fi
SRC_W="${SIZE_FIRST%x*}"
SRC_H="${SIZE_FIRST#*x}"

A_IN_CH="$(ffprobe -v error -select_streams a:0 -show_entries stream=channels -of csv=p=0 "$AUDIO" 2>/dev/null | head -n 1 || true)"
[ -n "$A_IN_CH" ] || die "no audio stream in $AUDIO"

DUR="$(awk -v n="$N" -v f="$FPS" 'BEGIN{printf "%.6f", n/f}')"
NSAMPLES=$((N * AUDIO_RATE / FPS))          # 1600 samples per frame at 48 kHz / 30 fps

# ---------------------------------------------------------------- filter graphs
# RGB -> BT.709 limited-range YUV 4:2:0, tagged as such
COLOR="scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"

if [ "$MODE" = "vertical" ]; then
  # foreground: full 16:9 picture, 1080 wide; height rounded to an even number
  FG_H="$(awk -v w="$SRC_W" -v h="$SRC_H" -v vw="$V_W" 'BEGIN{x=int(vw*h/w/2+0.5)*2; print x}')"
  [ "$FG_H" -lt "$V_H" ] || die "frames are not landscape enough for the vertical layout ($SIZE_FIRST)"
  TOP_H=$(((V_H - FG_H) / 2))
  BOT_H=$((V_H - FG_H - TOP_H))
  BOT_Y=$((TOP_H + FG_H))
  # All compositing is done in 16-bit planar RGB (no extra rounding, smooth dark
  # blur); the single RGB -> YUV conversion is the same one as in normal mode.
  VGRAPH="[0:v]format=gbrp16le,split=2[fg0][bg0];\
[bg0]scale=${V_W}:${V_H}:force_original_aspect_ratio=increase:flags=bicubic,crop=${V_W}:${V_H},gblur=sigma=${BG_BLUR}:steps=3,colorchannelmixer=rr=${BG_DARKEN}:gg=${BG_DARKEN}:bb=${BG_DARKEN},split=2[bgt][bgb];\
[bgt]crop=${V_W}:${TOP_H}:0:0[top];\
[bgb]crop=${V_W}:${BOT_H}:0:${BOT_Y}[bot];\
[fg0]scale=${V_W}:${FG_H}:flags=lanczos[fg];\
[top][fg][bot]vstack=inputs=3,${COLOR}[v]"
  OUT_SIZE="${V_W}x${V_H}"
else
  VGRAPH="[0:v]${COLOR}[v]"
  OUT_SIZE="$SIZE_FIRST"
fi
# audio: 48 kHz stereo, padded or cut to exactly N frames' worth of samples.
# Channels are routed by index (L->L, R->R at unity; mono to both sides at
# unity), so a WAV without a channel-layout tag needs no guessing.
case "$A_IN_CH" in
  1) A_IN_OPTS=(-guess_layout_max 0); A_ROUTE="pan=stereo|c0=c0|c1=c0" ;;
  2) A_IN_OPTS=(-guess_layout_max 0); A_ROUTE="pan=stereo|c0=c0|c1=c1" ;;
  *) A_IN_OPTS=();                    A_ROUTE="aformat=channel_layouts=stereo" ;;
esac
AGRAPH="[1:a]aresample=${AUDIO_RATE},${A_ROUTE},aformat=sample_fmts=fltp,apad=whole_len=${NSAMPLES},atrim=end_sample=${NSAMPLES},asetpts=N/SR/TB[a]"

# ---------------------------------------------------------------- encode
TMP="${OUT_DIR}/.assemble_intro.$$.tmp.mp4"
trap 'rm -f "$TMP"' EXIT
PATTERN="${FRAMES_DIR//%/%%}/frame_%04d.png"

echo "assemble_intro: $N frames ($SIZE_FIRST) @ $FPS fps = $DUR s, mode=$MODE"
echo "                audio: $AUDIO"
ffmpeg -hide_banner -loglevel warning -nostdin -y \
  -thread_queue_size 1024 -framerate "$FPS" -start_number 1 -i "$PATTERN" \
  "${A_IN_OPTS[@]}" -i "$AUDIO" \
  -filter_complex "${VGRAPH};${AGRAPH}" \
  -map "[v]" -map "[a]" \
  -frames:v "$N" \
  -c:v libx264 -profile:v high -preset slow -crf 16 -pix_fmt yuv420p \
  -g $((FPS / 2)) -bf 2 -flags +cgop \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -c:a aac -b:a 256k -ar "$AUDIO_RATE" -ac 2 -aac_pns 0 -aac_is 0 \
  -t "$DUR" -movflags +faststart -f mp4 "$TMP" \
  || die "ffmpeg failed"
mv -f "$TMP" "$OUT"
trap - EXIT

# ---------------------------------------------------------------- ffprobe summary
vprobe() { ffprobe -v error -select_streams v:0 -show_entries "stream=$1" -of default=nw=1:nk=1 "$OUT" | head -n 1; }
aprobe() { ffprobe -v error -select_streams a:0 -show_entries "stream=$1" -of default=nw=1:nk=1 "$OUT" | head -n 1; }
V_CODEC="$(vprobe codec_name)"; V_PROFILE="$(vprobe profile)"; V_PIX="$(vprobe pix_fmt)"
V_WH="$(vprobe width)x$(vprobe height)"; V_FPS="$(vprobe avg_frame_rate)"; V_RFPS="$(vprobe r_frame_rate)"
V_DUR="$(vprobe duration)"; V_BR="$(vprobe bit_rate)"
V_FRAMES="$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of default=nw=1:nk=1 "$OUT" | head -n 1)"
V_COLOR="$(vprobe color_space)/$(vprobe color_primaries)/$(vprobe color_transfer)/$(vprobe color_range)"
A_CODEC="$(aprobe codec_name)"; A_PROFILE="$(aprobe profile)"; A_RATE="$(aprobe sample_rate)"
A_CH="$(aprobe channels)"; A_DUR="$(aprobe duration)"; A_BR="$(aprobe bit_rate)"
F_DUR="$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$OUT")"
F_SIZE="$(ffprobe -v error -show_entries format=size -of default=nw=1:nk=1 "$OUT")"

echo "---------------------------------------------------------------- ffprobe"
echo "file        : $OUT ($F_SIZE bytes)"
echo "duration    : container $F_DUR s | video $V_DUR s | audio $A_DUR s"
echo "resolution  : $V_WH"
echo "fps         : $V_FPS (r_frame_rate $V_RFPS), $V_FRAMES frames"
echo "video codec : $V_CODEC ($V_PROFILE), $V_PIX, $(awk -v b="${V_BR:-0}" 'BEGIN{printf "%.0f", b/1000}') kb/s"
echo "color       : matrix/primaries/transfer/range = $V_COLOR"
echo "audio codec : $A_CODEC ($A_PROFILE), $A_RATE Hz, $A_CH ch, $(awk -v b="${A_BR:-0}" 'BEGIN{printf "%.0f", b/1000}') kb/s"
echo "------------------------------------------------------------------------"

# sanity: refuse to call it done if the file is not what was asked for
FAIL=0
[ "$V_CODEC" = "h264" ] && [ "$A_CODEC" = "aac" ] || { echo "CHECK FAILED: codecs are $V_CODEC + $A_CODEC, expected h264 + aac" >&2; FAIL=1; }
[ "$V_WH" = "$OUT_SIZE" ] || { echo "CHECK FAILED: resolution is $V_WH, expected $OUT_SIZE" >&2; FAIL=1; }
[ "$V_FPS" = "$FPS/1" ] || { echo "CHECK FAILED: frame rate is $V_FPS, expected $FPS/1" >&2; FAIL=1; }
[ "$V_FRAMES" = "$N" ] || { echo "CHECK FAILED: $V_FRAMES video frames in the file, expected $N" >&2; FAIL=1; }
awk -v v="$V_DUR" -v a="$A_DUR" -v d="$DUR" 'BEGIN{ok=(v-d<0.0005 && d-v<0.0005 && a-d<0.0005 && d-a<0.0005); exit ok?0:1}' \
  || { echo "CHECK FAILED: durations (video $V_DUR s, audio $A_DUR s) differ from $DUR s" >&2; FAIL=1; }
[ "$FAIL" -eq 0 ] || die "output written, but it does not match the spec (see above)"
echo "OK: $V_WH, $V_FRAMES frames @ $FPS fps, $DUR s, video and audio the same length"
