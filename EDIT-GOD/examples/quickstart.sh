#!/usr/bin/env bash
# EDIT GOD — quickstart that needs no footage of your own.
#
#   bash examples/quickstart.sh            # builds demo media, then runs each stage
#   bash examples/quickstart.sh --no-render  # skip the render/QC steps (fast)
#
# Every command below is the same one you would run on real footage — only the
# paths change. Nothing is generated outside workspace/.

set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3}
ASSETS=workspace/demo_assets
WIDTH=540
HEIGHT=960
FPS=24
DO_RENDER=1

while [ $# -gt 0 ]; do
  case "$1" in
    --no-render) DO_RENDER=0 ;;
    --hd) WIDTH=1080; HEIGHT=1920; FPS=30 ;;
    --fast) WIDTH=360; HEIGHT=640 ;;
    *) echo "unknown flag: $1" >&2; exit 2 ;;
  esac
  shift
done

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

step "0/6 doctor (ffmpeg present? which effects render?)"
"$PYTHON" scripts/doctor.py --selftest | tail -4 \
  || { echo "ffmpeg is required: pip install imageio-ffmpeg"; exit 3; }

step "1/6 demo media (a 4-shot reference, 6 source clips, a 120 BPM bed)"
if [ ! -f "$ASSETS/reference_edit.mp4" ]; then
  "$PYTHON" examples/make_demo_assets.py --out "$ASSETS"
else
  echo "reusing existing $ASSETS"
fi

step "2/6 analyse the reference edit"
"$PYTHON" scripts/analyze_video.py "$ASSETS/reference_edit.mp4" \
  --out workspace/refs/demo --summary | tail -12

step "3/6 turn that measurement into a creator DNA profile"
"$PYTHON" scripts/edit_god.py profile \
  --analyze workspace/refs/demo/analysis.json \
  --name "demo reference" --creator "demo" --dir workspace/profiles

PROFILE=workspace/profiles/demo.json
[ -f "$PROFILE" ] || { echo "profile missing: $PROFILE"; ls workspace/profiles; exit 2; }

step "4/6 build an executable timeline from your own clips"
"$PYTHON" scripts/create_timeline.py \
  --source "$ASSETS/sources/hero-blue.mp4" \
  --source "$ASSETS/sources/impact-red.mp4" \
  --source "$ASSETS/sources/speed-gold.mp4" \
  --music "$ASSETS/sources/music_120bpm.wav" \
  --profile "$PROFILE" \
  --character "Gojo" --traits "space,energy,anime" \
  --duration 8 --width "$WIDTH" --height "$HEIGHT" --fps "$FPS" \
  --out workspace/quickstart/timeline.json

if [ "$DO_RENDER" -eq 0 ]; then
  step "5/6 render skipped (--no-render)"
  step "6/6 memory"
  "$PYTHON" scripts/edit_god.py memory --feedback "quero mais velocity e menos flashes" | tail -3
  echo
  echo "timeline ready: workspace/quickstart/timeline.json"
  echo "render it later: $PYTHON scripts/render_video.py workspace/quickstart/timeline.json --out workspace/quickstart/edit.mp4"
  exit 0
fi

step "5/6 render MP4 (H.264 + AAC, loudness normalised)"
"$PYTHON" scripts/render_video.py workspace/quickstart/timeline.json \
  --out workspace/quickstart/edit.mp4 --quiet

step "5b/6 measure the render against the plan"
"$PYTHON" scripts/quality_check.py workspace/quickstart/edit.mp4 \
  --timeline workspace/quickstart/timeline.json --out workspace/quickstart/qc | head -16

step "6/6 creator memory — feedback becomes persistent dials"
"$PYTHON" scripts/edit_god.py memory --feedback "quero mais velocity e menos flashes" | tail -3

cat <<EOF

Done. Files:
  timeline : workspace/quickstart/timeline.json
  video    : workspace/quickstart/edit.mp4
  quality  : workspace/quickstart/qc/quality_report.md

Full autonomous run (analysis → character → music → plan → timeline → render →
QC → auto-fix → report) in one command:

  $PYTHON scripts/edit_god.py run \\
    --reference $ASSETS/reference_edit.mp4 \\
    --source $ASSETS/sources/wide-dark.mp4 \\
    --source $ASSETS/sources/hero-blue.mp4 \\
    --source $ASSETS/sources/impact-red.mp4 \\
    --music $ASSETS/sources/music_120bpm.wav \\
    --character "Gojo" --traits "space,energy,anime" \\
    --mode godmode --label my-edit --width $WIDTH --height $HEIGHT --fps $FPS
EOF
