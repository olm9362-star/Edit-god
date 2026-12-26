#!/usr/bin/env bash
# EDIT GOD — end-to-end demo.
#
#   bash examples/run_demo.sh          # 540x960, quality-gated
#   bash examples/run_demo.sh --fast   # 360x640, quickest
#   bash examples/run_demo.sh --hd     # 1080x1920
#
# Everything it generates is synthetic (ffmpeg lavfi) and lands in workspace/.

set -euo pipefail

cd "$(dirname "$0")/.."

WIDTH=540
HEIGHT=960
FPS=24
REVISE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --fast) WIDTH=360; HEIGHT=640; FPS=24; REVISE="--no-revise" ;;
    --hd)   WIDTH=1080; HEIGHT=1920; FPS=30 ;;
    *) echo "unknown flag: $1" >&2; exit 2 ;;
  esac
  shift
done

PYTHON=${PYTHON:-python3}
ASSETS=workspace/demo_assets

echo "==> doctor"
"$PYTHON" scripts/doctor.py || { echo "ffmpeg is required for the demo (pip install imageio-ffmpeg)"; exit 3; }

echo "==> building synthetic demo media"
"$PYTHON" examples/make_demo_assets.py --out "$ASSETS"

echo "==> running the full pipeline (${WIDTH}x${HEIGHT} @ ${FPS}fps)"
"$PYTHON" scripts/edit_god.py run \
  --reference "$ASSETS/reference_edit.mp4" \
  --source "$ASSETS/sources/wide-dark.mp4" \
  --source "$ASSETS/sources/hero-blue.mp4" \
  --source "$ASSETS/sources/impact-red.mp4" \
  --source "$ASSETS/sources/speed-gold.mp4" \
  --source "$ASSETS/sources/silence-cold.mp4" \
  --music "$ASSETS/sources/music_120bpm.wav" \
  --character "Gojo" --traits "space,energy,anime" \
  --mode godmode --label demo --width "$WIDTH" --height "$HEIGHT" --fps "$FPS" \
  ${REVISE}

LATEST=$(ls -dt workspace/sessions/*/ | head -1)
echo
echo "==> done. artifacts in ${LATEST}"
echo "    plan      : ${LATEST}artifacts/concept/plan.md"
echo "    timeline  : ${LATEST}artifacts/timeline/timeline.json"
echo "    video     : ${LATEST}render/final.mp4"
echo "    quality   : ${LATEST}artifacts/quality/quality_report.md"
echo "    report    : ${LATEST}artifacts/deliver/EDIT_GOD_REPORT.md"
