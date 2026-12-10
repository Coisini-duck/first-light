"""把网表 / 引脚表导出成 STM32CubeMX 的 .ioc。

    python scripts/export_ioc.py --pins samples/f103_diag/pins.json --out out/diag.ioc
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.export import stats, write_ioc        # noqa: E402
from first_light.mcu import detect_target              # noqa: E402
from first_light.parser import load_netlist, load_pins_json   # noqa: E402
from first_light.parser.ioc import load_ioc            # noqa: E402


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
    ap.add_argument("--mcu", default=None)
    args = ap.parse_args()

    prj = load(args.pins)
    model = args.mcu or detect_target(prj)[0] or "STM32F103C8"
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    text = write_ioc(prj, model, args.out, source=Path(args.pins).name)
    st = stats(prj, model)

    print(f"型号     : {model}")
    print(f"引脚     : {st.get('peripheral', 0) + st.get('gpio', 0)}")
    print(f"配成外设 : {st.get('peripheral', 0)}")
    print(f"落成 GPIO: {st.get('gpio', 0)}")
    print(f"输出     : {args.out}（{len(text)} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
