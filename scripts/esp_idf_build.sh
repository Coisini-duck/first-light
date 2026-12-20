#!/usr/bin/env bash
# 用真 ESP-IDF（WSL）编译 first-light 生成的 ESP32 工程。
#
#   python scripts/emit_esp_idf.py --pins samples/esp32_demo/pins.json --out build/esp32_real
#   bash scripts/esp_idf_build.sh build/esp32_real
#
# 依赖：WSL Ubuntu-24.04 里装了 ESP-IDF（~/esp/esp-idf，export.sh 可用）。
# 装法见 docs/esp_idf_build_20261220.md。
set -euo pipefail

OUT="${1:?用法: bash scripts/esp_idf_build.sh <out-dir>}"
if [ ! -f "$HOME/esp/esp-idf/export.sh" ]; then
  echo "找不到 $HOME/esp/esp-idf/export.sh —— 先按 docs/esp_idf_build_20261220.md 装 ESP-IDF" >&2
  exit 1
fi
# shellcheck disable=SC1091
source "$HOME/esp/esp-idf/export.sh" >/dev/null 2>&1

cd "$OUT"
idf.py set-target esp32
idf.py build
echo
echo "产物：$OUT/build/first_light.bin"
