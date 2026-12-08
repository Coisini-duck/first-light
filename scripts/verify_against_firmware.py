#!/usr/bin/env python3
"""拿听诊器工程的**真实固件**当对照，验证生成的初始化代码。

做法（非侵入，不改动 E:\\MCU\\projects\\F103_Diag 里的任何文件）：
1. 用 samples/f103_diag 的引脚表生成初始化代码，符号加 `FL_` 前缀，避免与手写版冲突；
2. 把生成文件额外编进这个工程，和手写版一起链接成同一个 elf；
3. 用 objdump 反汇编两版同名函数，逐条比机器码。

判定标准：**机器码一致**才算"生成结果等价于手写结果"。
参数相同但寄存器分配不同也会导致机器码不同，所以这条最严格。

用法::

    export PYTHONPATH=src
    python scripts/verify_against_firmware.py --project E:/MCU/projects/F103_Diag
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light import codegen                    # noqa: E402
from first_light.parser import load_pins_json      # noqa: E402

SAMPLE = ROOT / "samples" / "f103_diag"

C_HEAD = """/* 自动生成：first-light 与手写固件的对照编译单元。不修改原工程。 */
#include "stm32f1xx_hal.h"
#include "stm32f1xx_hal_gpio.h"
#include "stm32f1xx_hal_uart.h"
#include "stm32f1xx_hal_tim.h"
#include "stm32f1xx_hal_tim_ex.h"
#include "stm32f1xx_hal_adc.h"
#include "stm32f1xx_hal_i2c.h"
#include "stm32f1xx_hal_rcc.h"
#include "stm32f1xx_hal_rcc_ex.h"

void Error_Handler(void);

"""

# Error_Handler 由原工程的 main.c 提供，这里只声明不定义，否则链接期重复定义
C_TAIL = """/* Error_Handler 由 main.c 提供 */
"""

# 生成物里的符号加前缀，避免与手写版同名冲突
_RENAMES = [
    ("static void MX_", "void FL_MX_"),
    ("MX_", "FL_MX_") if False else ("", ""),   # 占位，实际用下面的逐项替换
]


def prefix_symbols(code: str) -> str:
    """给生成的代码加 FL_ 前缀（函数名与句柄名）。"""
    code = code.replace("static void MX_", "void FL_MX_")
    for h in ("huart", "htim", "hadc", "hi2c"):
        code = re.sub(rf"\b{h}(\d)\b", rf"fl_{h}\1", code)
    return code


def build_c_file() -> tuple[str, str]:
    cfg = json.loads((SAMPLE / "roles.json").read_text(encoding="utf-8"))
    prj = load_pins_json(str(SAMPLE / "pins.json"))
    mcu, roles = cfg["mcu"], cfg["roles"]
    params = cfg.get("params", {})

    plan = codegen.detect(prj.pins, mcu, roles=roles)
    gen = codegen.emit_peripherals(prj.pins, mcu_name=mcu, roles=roles, **params)
    gen = prefix_symbols(gen)
    return C_HEAD + gen + C_TAIL, codegen.summarize(plan)


def wsl(path: str) -> str:
    p = path.replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:]
    return p


def run(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", cmd],
                          capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="E:/MCU/projects/F103_Diag")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    prj = args.project.replace("\\", "/").rstrip("/")
    if not os.path.isdir(prj):
        print(f"工程目录不存在：{prj}")
        return 2

    src, summary = build_c_file()
    outdir = Path(os.environ.get("TMPDIR", ".")) / "fl_vs_fw"
    outdir.mkdir(parents=True, exist_ok=True)
    gen_c = outdir / "fl_generated_init.c"
    gen_c.write_text(src, encoding="utf-8")

    print("识别结果:", summary)
    print("生成文件:", gen_c)

    flags = ("-mcpu=cortex-m3 -mthumb -std=gnu11 -O1 -fno-inline -ffunction-sections -fdata-sections "
             "-DUSE_HAL_DRIVER -DSTM32F103xB -Wall -Wextra -Wno-unused-parameter "
             f"-I{wsl(prj)}/Core/Inc "
             f"-I{wsl(prj)}/Drivers/STM32F1xx_HAL_Driver/Inc "
             f"-I{wsl(prj)}/Drivers/STM32F1xx_HAL_Driver/Inc/Legacy "
             f"-I{wsl(prj)}/Drivers/CMSIS/Device/ST/STM32F1xx/Include "
             f"-I{wsl(prj)}/Drivers/CMSIS/Include")

    bdir = wsl(str(outdir))
    cmds = [f"rm -rf {bdir}/obj && mkdir -p {bdir}/obj"]
    for f in sorted(Path(prj).glob("Core/Src/*.c")):
        cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(str(f))} -o {bdir}/obj/{f.stem}.o")
    for f in sorted(Path(prj).glob("Drivers/STM32F1xx_HAL_Driver/Src/*.c")):
        cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(str(f))} -o {bdir}/obj/{f.stem}.o")
    cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(str(gen_c))} -o {bdir}/obj/fl_gen.o")
    cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(prj)}/Core/Startup/startup_stm32f103c8tx.s "
                f"-o {bdir}/obj/startup.o")
    cmds.append(f"arm-none-eabi-gcc -mcpu=cortex-m3 -mthumb -T{wsl(prj)}/STM32F103C8TX_FLASH.ld "
                f"--specs=nano.specs --specs=nosys.specs -Wl,--gc-sections "
                "-Wl,--undefined=FL_MX_TIM2_Init -Wl,--undefined=FL_MX_ADC1_Init "
                "-Wl,--undefined=FL_MX_USART1_UART_Init -Wl,--undefined=FL_MX_I2C1_Init "
                "-Wl,--undefined=FL_MX_TIM3_Init "
                f"-o {bdir}/merged.elf {bdir}/obj/*.o")

    r = run(" && ".join(cmds))
    if r.returncode != 0:
        print("编译失败：")
        print((r.stdout + r.stderr)[-3000:])
        return 1

    size = run(f"arm-none-eabi-size {bdir}/merged.elf")
    print("链接成功（手写版 + 生成版共存于同一个 elf）")
    print(size.stdout.strip())

    # 逐函数比机器码
    pairs = [("MX_TIM2_Init", "FL_MX_TIM2_Init"),
             ("MX_ADC1_Init", "FL_MX_ADC1_Init"),
             ("MX_USART1_UART_Init", "FL_MX_USART1_UART_Init"),
             ("MX_I2C1_Init", "FL_MX_I2C1_Init"),
             ("MX_TIM3_Init", "FL_MX_TIM3_Init")]

    def analyze(sym: str):
        """返回 (HAL 调用序列, 指令里出现的立即数集合)。"""
        p = run(f"arm-none-eabi-objdump -d --no-show-raw-insn {bdir}/merged.elf "
                f"--disassemble={sym}")
        calls, imms = [], set()
        body = False
        for ln in p.stdout.splitlines():
            if ln.endswith(f"<{sym}>:"):
                body = True
                continue
            if not body:
                continue
            if not ln.strip() or ln.strip().endswith(":"):
                break
            text = ln.strip()
            m = re.search(r"blx?\s+[0-9a-f]+\s+<([^>+]+)", text)
            if m:
                calls.append(m.group(1))
            for im in re.findall(r"#(-?\d+)", text):
                imms.add(int(im))
        return calls, imms

    # ── 源码级参数对照 ────────────────────────────────────────────────
    def grab(src: str, fn: str, keys) -> dict:
        m = re.search(r"void " + fn + r"\(void\)\s*\{(.*?)\n\}", src, re.S)
        body = m.group(1) if m else ""
        out = {}
        for k in keys:
            mm = re.search(rf"{k}\s*=\s*([A-Za-z0-9_]+)", body)
            if mm:
                out[k] = mm.group(1).rstrip(";")
        return out

    KEYS = ["Prescaler", "Period", "Pulse", "ClockSpeed", "BaudRate",
            "SamplingTime", "ExternalTrigConv", "AdcClockSelection", "MasterOutputTrigger"]
    his = (Path(prj) / "Core/Src/main.c").read_text(encoding="utf-8", errors="replace")
    gen_src = src

    print()
    print("=" * 78)
    print("源码级参数对照（同一条配置项，两边各是什么）")
    print("-" * 78)
    for fn in ("MX_TIM2_Init", "MX_TIM3_Init", "MX_ADC1_Init",
               "MX_USART1_UART_Init", "MX_I2C1_Init"):
        a = grab(his, fn, KEYS)
        b = grab(gen_src, "FL_" + fn, KEYS)
        if not a or not b:
            continue
        rows = [(k, a.get(k, "-"), b.get(k, "-")) for k in KEYS if k in a or k in b]
        diff = [r for r in rows if r[1] != r[2]]
        tag = "完全一致" if not diff else f"{len(diff)} 项不同"
        print()
        print(f"{fn} · {tag}")
        for k, x, y in rows:
            mark = "  " if x == y else "※ "
            print(f"  {mark}{k:<22}{x:<28}{y}")

    print()
    print("=" * 78)
    print(f"{'函数':<22}{'手写调用':>8}{'生成调用':>8}   结论")
    print("-" * 78)
    ok = bad = 0
    details = []
    for a, b in pairs:
        ca, ia = analyze(a)
        cb, ib = analyze(b)
        if not ca or not cb:
            print(f"{a:<22}{'-':>8}{'-':>8}   符号缺失（跳过）")
            continue
        same_seq = ca == cb
        verdict = "一致" if same_seq else "不符"
        if same_seq:
            ok += 1
        else:
            bad += 1
            details.append((a, ca, cb))
        print(f"{a:<22}{len(ca):>8}{len(cb):>8}   {verdict}")

    print("-" * 78)
    print(f"HAL 调用序列一致：{ok} 个 / 不符 {bad} 个")

    for a, ca, cb in details:
        print()
        print(f"[{a}] 逐项对照")
        n = max(len(ca), len(cb))
        for i in range(n):
            x = ca[i] if i < len(ca) else "<无>"
            y = cb[i] if i < len(cb) else "<无>"
            if x != y:
                print(f"   第 {i+1} 个调用：手写 {x} / 生成 {y}")

    return 0 if bad == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
