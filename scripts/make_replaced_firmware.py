#!/usr/bin/env python3
"""把生成的外设初始化**真正替换进固件**，编出可烧录的 hex。

和 `verify_against_firmware.py` 的区别：那个是"两版共存比较"，这个是"生成版上岗"——
main.c 里 5 个外设初始化函数体被生成的代码替换，其余（GPIO / NVIC / 时钟树 / 业务逻辑）原样保留。

为什么不动 GPIO：外设引脚必须是复用模式（PA0=AF_PP、PA1=ANALOG、PB6/7=AF_OD），
那是 MSP/GPIO 初始化的事，生成器按网络名猜不出来。替换它会直接把串口和 I2C 配死。

用法::

    export PYTHONPATH=src
    python scripts/make_replaced_firmware.py --project E:/MCU/projects/F103_Diag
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

# 只替换这 5 个。MX_GPIO_Init 与 MX_ADC1_NVIC_Init 保留原样，理由见文件头。
REPLACE = ["MX_USART1_UART_Init", "MX_I2C1_Init", "MX_TIM2_Init",
           "MX_TIM3_Init", "MX_ADC1_Init"]


def wsl(path: str) -> str:
    p = path.replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:]
    return p


def run(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", cmd],
                          capture_output=True, text=True)


def gen_blocks() -> dict:
    """生成代码，切成 {函数名: 完整函数文本}。"""
    cfg = json.loads((SAMPLE / "roles.json").read_text(encoding="utf-8"))
    prj = load_pins_json(str(SAMPLE / "pins.json"))
    code = codegen.emit_peripherals(prj.pins, mcu_name=cfg["mcu"],
                                    roles=cfg["roles"], **cfg.get("params", {}))
    blocks = {}
    for m in re.finditer(r"static void (MX_\w+)\(void\)\n\{(.*?)\n\}", code, re.S):
        blocks[m.group(1)] = f"static void {m.group(1)}(void)\n{{{m.group(2)}\n}}"
    return blocks


def replace_in_source(src: str, blocks: dict) -> tuple[str, list, list]:
    done, missing = [], []
    for fn in REPLACE:
        new = blocks.get(fn)
        if not new:
            missing.append(fn)
            continue
        pat = re.compile(rf"static void {fn}\(void\)\n\{{.*?\n\}}", re.S)
        if not pat.search(src):
            missing.append(fn)
            continue
        src = pat.sub(lambda m: new, src, count=1)
        done.append(fn)
    return src, done, missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="E:/MCU/projects/F103_Diag")
    args = ap.parse_args()

    prj = args.project.replace("\\", "/").rstrip("/")
    out = Path(os.environ.get("TMPDIR", ".")) / "fl_replaced"
    out.mkdir(parents=True, exist_ok=True)

    blocks = gen_blocks()
    src = (Path(prj) / "Core/Src/main.c").read_text(encoding="utf-8", errors="replace")
    new_src, done, missing = replace_in_source(src, blocks)

    (out / "main.c").write_text(new_src, encoding="utf-8")
    print(f"已替换 {len(done)} 个函数：{', '.join(done)}")
    if missing:
        print(f"⚠️ 未替换：{', '.join(missing)}")
    print(f"新 main.c: {out/'main.c'}（原 {len(src)} 字节 → {len(new_src)} 字节）")
    print("保留原样：MX_GPIO_Init、MX_ADC1_NVIC_Init、SystemClock_Config、全部业务逻辑")

    flags = ("-mcpu=cortex-m3 -mthumb -std=gnu11 -O2 -ffunction-sections -fdata-sections "
             "-DUSE_HAL_DRIVER -DSTM32F103xB -Wall -Wextra -Wno-unused-parameter "
             f"-I{wsl(prj)}/Core/Inc "
             f"-I{wsl(prj)}/Drivers/STM32F1xx_HAL_Driver/Inc "
             f"-I{wsl(prj)}/Drivers/STM32F1xx_HAL_Driver/Inc/Legacy "
             f"-I{wsl(prj)}/Drivers/CMSIS/Device/ST/STM32F1xx/Include "
             f"-I{wsl(prj)}/Drivers/CMSIS/Include")
    o = wsl(str(out))
    cmds = [f"rm -rf {o}/obj && mkdir -p {o}/obj"]
    for f in sorted(Path(prj).glob("Core/Src/*.c")):
        if f.name == "main.c":
            continue                                   # 用替换后的版本
        cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(str(f))} -o {o}/obj/{f.stem}.o")
    for f in sorted(Path(prj).glob("Drivers/STM32F1xx_HAL_Driver/Src/*.c")):
        cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(str(f))} -o {o}/obj/{f.stem}.o")
    cmds.append(f"arm-none-eabi-gcc {flags} -c {o}/main.c -o {o}/obj/main.o 2> {o}/main.log")
    cmds.append(f"arm-none-eabi-gcc {flags} -c {wsl(prj)}/Core/Startup/startup_stm32f103c8tx.s "
                f"-o {o}/obj/startup.o")
    cmds.append(f"arm-none-eabi-gcc -mcpu=cortex-m3 -mthumb -T{wsl(prj)}/STM32F103C8TX_FLASH.ld "
                f"--specs=nano.specs --specs=nosys.specs -Wl,--gc-sections "
                f"-o {o}/replaced.elf {o}/obj/*.o")
    cmds.append(f"arm-none-eabi-objcopy -O ihex {o}/replaced.elf {o}/replaced.hex")

    r = run(" && ".join(cmds))
    if r.returncode != 0:
        print("编译失败：")
        print((r.stdout + r.stderr)[-2500:])
        log = run(f"cat {o}/main.log 2>/dev/null | head -30")
        if log.stdout.strip():
            print("main.c 告警/错误：")
            print(log.stdout)
        return 1

    warn = run(f"cat {o}/main.log 2>/dev/null | grep -c warning || true")
    print()
    print("编译成功")
    print(run(f"arm-none-eabi-size {o}/replaced.elf").stdout.strip())
    print(f"main.c 告警数：{warn.stdout.strip()}")
    hexf = out / "replaced.hex"
    print(f"待烧录：{hexf}（{hexf.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
