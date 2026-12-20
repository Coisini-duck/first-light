#!/usr/bin/env python3
"""编译校验：把生成的 `MX_GPIO_Init()` 交给真正的 ARM 编译器编一遍。

这一步补的是 README 里那句「未证明能编过」——
**只做语法/类型检查（`-c`，不链接）**，但足以证明生成的代码是合法的 C，
不是"看起来像 HAL 代码的字符串"。

用法::

    export PYTHONPATH=src
    python scripts/check_compile.py --gcc "E:/toolchains/.../bin/arm-none-eabi-gcc.exe" \\
        --hal "E:/MCU/projects/F103_LED"

    # 或者把 gcc 放进 PATH / 设 ARM_GCC 环境变量
    ARM_GCC=E:/toolchains/.../arm-none-eabi-gcc.exe python scripts/check_compile.py

依赖：工程目录下要有 HAL 与 CMSIS 头（CubeMX 生成的工程都有）。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import codegen, pinmap                      # noqa: E402
from first_light.parser import load_pins_json                # noqa: E402

# 一块最小 STM32F103 板：LED 在 PC13，按键在 PA0
DEMO_PINS = [
    {"sheet": "S/P1", "ref": "U1", "pin": "10", "name": "PC13", "x": 0, "y": 0, "dir": "right", "net": "LED_NET"},
    {"sheet": "S/P1", "ref": "U1", "pin": "11", "name": "PA0/WKUP", "x": 0, "y": 0, "dir": "right", "net": "KEY_NET"},
    {"sheet": "S/P1", "ref": "U1", "pin": "8", "name": "VSS", "x": 0, "y": 0, "dir": "down", "net": "GND"},
]

# 家族 → 编译选项 / 容量宏 / 头文件目录 / HAL 头（2026-12-20 补 F4）
FAMILIES = {
    "f1": {
        "mcu": "STM32F103C8Tx",
        "cpu": ["-mcpu=cortex-m3", "-mthumb"],
        "define": "STM32F103xB",
        "header": "stm32f1xx_hal.h",
        "includes": [
            "Drivers/STM32F1xx_HAL_Driver/Inc",
            "Drivers/CMSIS/Device/ST/STM32F1xx/Include",
            "Drivers/CMSIS/Include",
            "Core/Inc",
        ],
    },
    "f4": {
        "mcu": "STM32F401CC",
        "cpu": ["-mcpu=cortex-m4", "-mthumb", "-mfpu=fpv4-sp-d16", "-mfloat-abi=hard"],
        "define": "STM32F401xC",
        "header": "stm32f4xx_hal.h",
        "includes": [
            "Drivers/STM32F4xx_HAL_Driver/Inc",
            "Drivers/STM32F4xx_HAL_Driver/Inc/Legacy",
            "Drivers/CMSIS/Device/ST/STM32F4xx/Include",
            "Drivers/CMSIS/Include",
            "Core/Inc",
        ],
    },
}
REQUIRED_INCLUDES = FAMILIES["f1"]["includes"]      # 兼容旧引用（F1 默认）


def find_gcc(cli: str | None) -> str:
    for cand in (cli, os.environ.get("ARM_GCC")):
        if cand and Path(cand).exists():
            return str(cand)
    from shutil import which
    w = which("arm-none-eabi-gcc")
    if w:
        return w
    raise SystemExit(
        "找不到 arm-none-eabi-gcc。用 --gcc 指定，或设 ARM_GCC 环境变量，或加进 PATH。"
    )


def build_translation_unit(hal_root: Path, family: str = "f1") -> str:
    """把生成的函数拼成一个可编译的 .c 单元。"""
    fam = FAMILIES[family]
    prj = load_pins_json_from_dict(DEMO_PINS)
    pins = pinmap.mcu_pins(prj)
    body = codegen.emit_gpio_init(pins, mcu_name=fam["mcu"])
    return (
        "/* 由 scripts/check_compile.py 生成 —— 仅用于编译校验 */\n"
        f'#include "{fam["header"]}"\n\n'
        f"{body}\n\n"
        "/* 引用一次，避免 static 未使用告警 */\n"
        "void first_light_smoke(void) { MX_GPIO_Init(); }\n"
    )


def load_pins_json_from_dict(rows):
    """复用 load_pins_json，但输入是内存里的列表。"""
    import tempfile as _tf
    fd, path = _tf.mkstemp(suffix=".json")
    os.close(fd)
    Path(path).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    try:
        return load_pins_json(path)
    finally:
        os.unlink(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gcc", help="arm-none-eabi-gcc 路径")
    ap.add_argument("--hal", help="含 Drivers/ 与 Core/ 的 CubeMX 工程目录")
    ap.add_argument("--mcu", default=None,
                    help="目标型号：不给=F1（STM32F103C8）；给 STM32F401CC 走 F4（头文件/CMSIS 目录换 F4）")
    args = ap.parse_args()

    family = "f4" if (args.mcu or "").lower().startswith("stm32f4") else "f1"
    fam = FAMILIES[family]

    gcc = find_gcc(args.gcc)
    hal = args.hal or os.environ.get("HAL_PROJECT") or r"E:\MCU\projects\F103_LED"
    hal_root = Path(hal)
    if not hal_root.is_dir():
        raise SystemExit(f"找不到工程目录：{hal_root}")

    missing = [i for i in fam["includes"] if not (hal_root / i).is_dir()]
    if missing:
        raise SystemExit(f"{hal_root} 下缺少这些头目录：{missing}")

    src = build_translation_unit(hal_root, family)
    with tempfile.TemporaryDirectory() as td:
        c_file = Path(td) / "first_light_gpio.c"
        o_file = Path(td) / "first_light_gpio.o"
        c_file.write_text(src, encoding="utf-8")

        cmd = [
            gcc, *fam["cpu"], "-std=c11",
            "-Wall", "-Wextra", "-Wno-unused-parameter",
            "-Os", "-c",
            f"-D{fam['define']}", "-DUSE_HAL_DRIVER",
            *[f"-I{hal_root / i}" for i in fam["includes"]],
            str(c_file), "-o", str(o_file),
        ]
        print("编译命令：")
        print("  " + " ".join(cmd))
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        obj_size = o_file.stat().st_size if o_file.exists() else 0

    print("\n--- gcc 输出 ---")
    if r.stdout.strip():
        print(r.stdout)
    if r.stderr.strip():
        print(r.stderr)
    print("----------------")

    if r.returncode == 0:
        print(f"\n✅ 编译通过（退出码 0，目标文件 {obj_size} 字节）")
        print("   说明：只做了 -c 编译，未链接、未烧录。")
        return 0
    print(f"\n❌ 编译失败（退出码 {r.returncode}）")
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
