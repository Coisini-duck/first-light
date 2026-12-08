#!/usr/bin/env python3
"""真实案例：拿听诊器工程（STM32F103C8T6）的引脚表，生成外设初始化代码。

这个例子存在的意义：**证明生成器在真实工程上可用**，而不只是在测试夹具上。
用例的引脚用途来自 `E:\\MCU\\projects\\F103_Diag` 里已经烧进板子的固件。

用法::

    export PYTHONPATH=src
    python scripts/demo_f103_diag.py              # 打印代码
    python scripts/demo_f103_diag.py --out out.c  # 存成文件，拿去编译
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light import codegen                      # noqa: E402
from first_light.parser import load_pins_json        # noqa: E402

SAMPLE = ROOT / "samples" / "f103_diag"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="把生成的代码写到这个文件")
    args = ap.parse_args()

    cfg = json.loads((SAMPLE / "roles.json").read_text(encoding="utf-8"))
    prj = load_pins_json(str(SAMPLE / "pins.json"))

    mcu = cfg["mcu"]
    roles = cfg["roles"]
    params = cfg.get("params", {})

    plan = codegen.detect(prj.pins, mcu, roles=roles)
    print("== 引脚表 ==")
    for p in prj.pins:
        print(f"  {p.semantic_name:<6} pin {p.number:<3} net={p.net}")
    print()
    print("== 识别结果 ==")
    print("  ", codegen.summarize(plan))
    if plan.notes:
        for n in plan.notes:
            print("   note:", n)
    if plan.unknown:
        print("   未识别：", ", ".join(p.semantic_name or "?" for p in plan.unknown))
    print()

    code = codegen.emit_gpio_init(prj.pins, mcu_name=mcu,
                                  exclude=codegen.claimed_pins(plan))
    code += "\n"
    code += codegen.emit_peripherals(prj.pins, mcu_name=mcu, roles=roles, **params)

    print("== 生成的代码 ==")
    print(code)

    if args.out:
        Path(args.out).write_text(code, encoding="utf-8")
        print(f"已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
