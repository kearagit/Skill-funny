#!/usr/bin/env bash
set -euo pipefail

# Run this on a machine with internet access to generate:
#   - Khmer Edge TTS neural voices (km-KH-PisethNeural & km-KH-SreymomNeural)
#   - Crisp properly-shaped Khmer subtitles (NotoSansKhmer-Bold.ttf)
#   - Final 1080x1920 30fps MP4 + matching UTF-8 SRT file

FONT_DIR="stickman-km/fonts"
FONT_FILE="${FONT_DIR}/NotoSansKhmer-Bold.ttf"
FONT_URL="https://github.com/googlefonts/noto-fonts/raw/main/hinted/ttf/NotoSansKhmer/NotoSansKhmer-Bold.ttf"

echo "1) Installing/checking Python packages (pillow, numpy, edge-tts)..."
python3 -m pip install --upgrade pillow numpy edge-tts

echo "2) Checking ffmpeg..."
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. Installing imageio-ffmpeg fallback..."
  python3 -m pip install imageio-ffmpeg
fi

echo "3) Ensuring crisp Khmer font (NotoSansKhmer-Bold.ttf)..."
mkdir -p "${FONT_DIR}"
if [ ! -f "${FONT_FILE}" ]; then
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL -o "${FONT_FILE}" "${FONT_URL}"
  else
    python3 -c "import urllib.request; urllib.request.urlretrieve('${FONT_URL}', '${FONT_FILE}')"
  fi
fi

echo "4) Rendering Khmer skit with Edge TTS voices and Noto Sans Khmer subtitles..."
python3 stickman-km/engine/render.py skits/raise-day-km.json --voice free --out out/raise-day-km.mp4

echo "Done! Outputs:"
echo "  - out/raise-day-km.mp4"
echo "  - out/raise-day-km.srt"
