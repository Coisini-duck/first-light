#!/usr/bin/env python3
"""编译校验：把生成的外设初始化代码交给真正的 ARM 编译器编一遍。

和 `check_compile.py` 的区别：那个只编 GPIO，这个编 **串口 + 定时器 PWM + ADC**，
它更依赖 HAL 的类型与枚举命名，编过才算数。

只做 `-c`（编译成 .o，不链接），足以证明：
- 生成的代码是合法 C，不是"看起来像 HAL 的字符串"
- 用到的 HAL 类型/枚举/宏在真实头文件里存在

用法::

    export PYTHONPATH=src
    python scripts/check_compile_peripherals.py --project E:/MCU/projects/F103_Diag

`--project` 指向一个 CubeMX 生成的工程目录（要有 Core/Inc 与 Drivers）。
默认用 WSL 里的 arm-none-eabi-gcc；也可用 `--gcc` 指定 Windows 下的可执行文件。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import codegen                        # noqa: E402
from first_light.parser.esch2 import Pin               # noqa: E402

# 取自听诊器工程（E:\MCU\projects\F103_Diag）真实固件的引脚用途：
# PA0 = TIM2_CH1 PWM 输出 → 桥焊 → PA1 = ADC1_IN1；PA9/PA10 = USART1；PC13 = 板载 LED
DEMO_PINS = [
    Pin("U1", "10", semantic_name="PC13", net="LED_PC13"),
    Pin("U1", "11", semantic_name="PA0", net="PWM_OUT"),
    Pin("U1", "12", semantic_name="PA1", net="ADC_IN"),
    Pin("U1", "30", semantic_name="PA9", net="UART1_TX"),
    Pin("U1", "31", semantic_name="PA10", net="UART1_RX"),
    Pin("U1", "8", semantic_name="VSS", net="GND"),
]

DEMO_ROLES = {
    "PA0": "TIM2_CH1",
    "PA1": "ADC1_IN1",
    "PA9": "USART1_TX",
    "PA10": "USART1_RX",
}

C_TEMPLATE = """/* 编译校验用：include 真实 CubeMX 头文件 + 生成代码 */
#include "stm32f1xx_hal.h"
#include "stm32f1xx_hal_gpio.h"
#include "stm32f1xx_hal_uart.h"
#include "stm32f1xx_hal_tim.h"
#include "stm32f1xx_hal_tim_ex.h"
#include "stm32f1xx_hal_adc.h"

void Error_Handler(void);

/* ───── 以下为 first-light 生成的内容 ───── */

{gpio}
{periph}
/* ───── 生成内容结束 ───── */

void Error_Handler(void)
{{
  for (;;) {{ }}
}}
"""


def build_source(mcu: str = "STM32F103C8Tx") -> tuple[str, str]:
    plan = codegen.detect(DEMO_PINS, mcu, roles=DEMO_ROLES)
    gpio = codegen.emit_gpio_init(DEMO_PINS, mcu_name=mcu,
                                  exclude=codegen.claimed_pins(plan))
    periph = codegen.emit_peripherals(DEMO_PINS, mcu_name=mcu, roles=DEMO_ROLES)
    return C_TEMPLATE.format(gpio=gpio, periph=periph), periph


def compile_with_wsl(c_path: str, project: str, gcc: str | None) -> tuple[int, str]:
    inc = [
        f"-I{project}/Core/Inc",
        f"-I{project}/Drivers/STM32F1xx_HAL_Driver/Inc",
        f"-I{project}/Drivers/STM32F1xx_HAL_Driver/Inc/Legacy",
        f"-I{project}/Drivers/CMSIS/Device/ST/STM32F1xx/Include",
        f"-I{project}/Drivers/CMSIS/Include",
    ]
    out_o = os.path.splitext(c_path)[0] + ".o"
    if gcc:
        cmd = [gcc, "-mcpu=cortex-m3", "-mthumb", "-std=gnu11", "-Wall", "-Wextra",
               # 片段里没有人调用生成的初始化函数：这是校验方式带来的假告警，不是代码缺陷
               "-Wno-unused-function",
               "-DSTM32F103xB", "-DUSE_HAL_DRIVER", *inc, "-c", c_path, "-o", out_o]
        p = subprocess.run(cmd, capture_output=True, text=True)
        return p.returncode, (p.stdout + p.stderr)

    # 路径转成 WSL 风格：C:/x -> /mnt/c/x
    def wslpath(p: str) -> str:
        p = p.replace("\\", "/")
        if len(p) > 1 and p[1] == ":":
            return "/mnt/" + p[0].lower() + p[2:]
        return p

    args = " ".join(wslpath(x) if not x.startswith("-I") else
                    "-I" + wslpath(x[2:]) for x in
                    ["-mcpu=cortex-m3", "-mthumb", "-std=gnu11", "-Wall", "-Wextra",
                     "-Wno-unused-function",
                     "-DSTM32F103xB", "-DUSE_HAL_DRIVER", *inc])
    shell = (f"arm-none-eabi-gcc {args} -c {wslpath(c_path)} -o {wslpath(out_o)}")
    p = subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", shell],
                       capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="E:/MCU/projects/F103_Diag",
                    help="CubeMX 工程目录（需含 Core/Inc 与 Drivers）")
    ap.add_argument("--gcc", default=None, help="Windows 下的 arm-none-eabi-gcc 路径")
    ap.add_argument("--keep", action="store_true", help="保留生成的 .c 便于人工检查")
    args = ap.parse_args()

    src, periph = build_source()
    tmpdir = tempfile.mkdtemp(prefix="fl_compile_")
    c_path = os.path.join(tmpdir, "snippet.c")
    Path(c_path).write_text(src, encoding="utf-8")

    print("生成摘要：", periph.splitlines()[0] if periph else "(空)")
    rc, log = compile_with_wsl(c_path, args.project, args.gcc)
    out_o = os.path.splitext(c_path)[0] + ".o"

    if rc == 0:
        size = os.path.getsize(out_o) if os.path.exists(out_o) else 0
        print(f"编译通过 · .o {size} 字节 · 零错误")
        if log.strip():
            print("告警：")
            print(log.strip())
        else:
            print("告警：无（-Wall -Wextra）")
        if args.keep:
            print("源码保留在：", c_path)
        else:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return 0

    print("编译失败：")
    print(log)
    print("源码保留在：", c_path)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
