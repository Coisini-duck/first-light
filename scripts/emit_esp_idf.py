"""引脚表 → ESP-IDF 工程。

    python scripts/emit_esp_idf.py --pins samples/f103_diag/pins.json --out build/esp32
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.parser import load_netlist, load_pins_json   # noqa: E402
from first_light.parser.ioc import load_ioc                    # noqa: E402
from first_light.targets import esp_idf                        # noqa: E402


def load(path: str):
    low = path.lower()
    if low.endswith(".ioc"):
        return load_ioc(path)
    if low.endswith(".net"):
        return load_netlist(path)
    return load_pins_json(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mcu", default="ESP32")
    args = ap.parse_args()

    prj = load(args.pins)
    info = esp_idf.write(args.out, prj.pins, args.mcu)

    print(f"输出      : {info['out']}")
    print(f"配置引脚  : {info['pins']}")
    print(f"跳过引脚  : {len(info['skipped'])}")
    for gpio, net, why in info["skipped"]:
        tag = f"GPIO{gpio:<2d}" if gpio >= 0 else "  --  "
        print(f"  {tag} ({net or '-'}) — {why}")

    hard = [s for s in info["skipped"] if s[0] in esp_idf.FLASH_PINS]
    if hard:
        print("\n✗ 占用了 SPI flash 脚，生成的固件无法启动")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
