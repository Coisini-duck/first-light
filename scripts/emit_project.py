#!/usr/bin/env python3
"""从网表生成**能编译出 hex** 的完整 STM32 工程。

这是"端到端"的证明：输入一个 `.net` / `pins.json`，输出一个 `make` 就能出固件的工程。

用法::

    python scripts/emit_project.py \\
        --pins samples/f103_diag/pins.json \\
        --sdk  E:/MCU/projects/F103_Diag \\
        --out  build/out_f103_diag \\
        --build

`--build` 用 WSL 里的 arm-none-eabi-gcc 编译（Windows 侧没有装工具链）。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.project import emit_project      # noqa: E402
from first_light.checks import check, summarise    # noqa: E402
from first_light.csrc import report_tree as csrc_report_tree   # noqa: E402
from first_light.parser import load_netlist, load_pins_json   # noqa: E402
from first_light.parser.ioc import load_ioc        # noqa: E402


def wsl_path(p: str) -> str:
    """Windows 路径 → WSL 路径。"""
    p = str(p).replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:]
    return p


def sh(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", cmd],
                          capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins", required=True)
    ap.add_argument("--sdk", required=True, help="含 Drivers/ 与 Core/Startup 的 CubeMX 工程目录")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mcu", default=None, help="不给则按网表器件型号自动识别")
    ap.add_argument("--llm", default=None, help="厂商名；给了就让模型判规则认不出的引脚")
    ap.add_argument("--ref", default=None, help="多板工程：用哪个位号当 MCU（如 U1）；不给则自动")
    ap.add_argument("--build", action="store_true", help="生成后调用 make 编译")
    args = ap.parse_args()

    info = emit_project(pins_path=args.pins, sdk_dir=args.sdk, out_dir=args.out,
                        mcu_name=args.mcu, sdk_for_makefile=wsl_path(args.sdk),
                        use_llm=args.llm, mcu_ref=args.ref)

    print(f"输出目录   : {info['out']}")
    print(f"目标型号   : {info.get('target')} —— {info.get('target_note')}")
    if info.get("package_problems"):
        print(f"⚠️ 封装问题 : {'; '.join(info['package_problems'][:5])}")
    print(f"引脚/器件  : {info['pins']} / {info['parts']}")
    print(f"识别外设   : {info['peripherals']}")

    # 反向检查：生成成功不等于配置成立（复用冲突/网络名不符/共用总线）
    try:
        low = args.pins.lower()
        prj = (load_ioc(args.pins) if low.endswith(".ioc")
               else load_netlist(args.pins) if low.endswith(".net")
               else load_pins_json(args.pins))
        print()
        print(summarise(check(prj, args.mcu or info.get("target", ""))))
    except Exception as exc:
        print(f"反向检查跳过：{type(exc).__name__}: {exc}")

    # 源码纪律检查：引脚表对了代码仍可能出错（向量名拼错 / 非 volatile / SysTick 重配 / printf 无重定向）
    try:
        print()
        print(csrc_report_tree(args.out, args.mcu or info.get("target", "")))
    except Exception as exc:
        print(f"源码纪律检查跳过：{type(exc).__name__}: {exc}")
    print(f"外设占用脚 : {', '.join(info['claimed']) or '（无）'}")
    if info["missing"]:
        print(f"⚠️  SDK 缺文件: {', '.join(info['missing'])}")
    if info["llm"]:
        print(f"模型       : {info['llm'].get('llm')}")

    if not args.build:
        print("\n加 --build 可顺便编译")
        return 0

    out = wsl_path(args.out)
    print("\n=== make ===")
    # pipefail：否则 `make | tail` 的退出码是 tail 的，会把编译失败当成功
    r = sh(f"set -o pipefail; cd {out} && make -j4 2>&1 | tail -40")
    log = r.stdout.strip() or r.stderr.strip()
    print(log)
    if r.returncode != 0:
        # 容量不够是最常见的失败，而且最容易被误读成"代码有错"
        if "overflowed by" in log:
            print("")
            print("=" * 60)
            print("容量不够：这个型号的 Flash/RAM 装不下当前固件。")
            print("链接脚本已按型号生成，所以这一条在链接期就被拦住了——")
            print("换成 C8（64K）/ CB（128K），或去掉自测与 printf 后再试。")
            print("=" * 60)
        return 1

    elf = Path(args.out) / "build" / "app.elf"
    hexf = Path(args.out) / "build" / "app.hex"
    if not elf.exists():
        print("make 返回成功但没有 app.elf")
        return 1
    print(f"\napp.elf : {elf.stat().st_size:,} 字节")
    if hexf.exists():
        print(f"app.hex : {hexf.stat().st_size:,} 字节")
    size = sh(f"cd {out} && arm-none-eabi-size build/app.elf")
    print(size.stdout.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
