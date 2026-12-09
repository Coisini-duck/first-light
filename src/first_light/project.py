"""从网表生成**能直接编译**的 STM32 工程。

和 `codegen` 的分工
-------------------
`codegen` 产出的是「代码片段」，粘进别人的工程用。
这个模块产出的是「一个完整工程」：`main.c` + 启动文件 + 链接脚本 + Makefile，
`make` 出来就是 `.hex`。两者都要有——片段能嵌进已有工程，工程能证明链路真的通。

为什么必须自己生成复用引脚配置
------------------------------
`emit_peripherals()` **只生成外设控制器本身**（USART/I2C/TIM/ADC 的初始化），
不碰 GPIO：PA9 要 `AF_PP`、PB6/PB7 要 `AF_OD`、PA1 要 `ANALOG`。
这些不配，代码能编过，但外设一个也不工作——串口没输出、I2C 拉不起来。
所以这里补 `MX_Periph_GPIO_Init()`。

生成的工程结构::

    <out>/
      Core/Inc/main.h
      Core/Inc/stm32f1xx_hal_conf.h     ← 从 SDK 复制
      Core/Inc/stm32f1xx_it.h           ← 从 SDK 复制
      Core/Src/main.c                   ← 生成
      Core/Src/stm32f1xx_it.c           ← 从 SDK 复制
      Core/Src/system_stm32f1xx.c       ← 从 SDK 复制
      Core/Startup/startup_stm32f103c8tx.s ← 从 SDK 复制
      STM32F103C8TX_FLASH.ld            ← 从 SDK 复制
      Makefile

HAL / CMSIS 的头和源**不复制**，由 Makefile 的 `SDK_DIR` 指过去——
一个 STM32 工程里 HAL 有上百个文件，复制一份会让这个仓库变成垃圾场。
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import codegen
from .mcu import detect_target, validate_package
from .parser import load_netlist, load_pins_json
from .pinmap import mcu_pins, parse_port_pin
from .pinmap.roles_llm import refine

# 从 SDK 复制的小文件（启动文件、链接脚本、中断向量表这些）
COPY_FILES = [
    ("Core/Startup/startup_stm32f103c8tx.s", "Core/Startup"),
    ("STM32F103C8TX_FLASH.ld", "."),
    ("Core/Inc/stm32f1xx_hal_conf.h", "Core/Inc"),
    ("Core/Src/system_stm32f1xx.c", "Core/Src"),
    # printf 需要：syscalls.c 提供 _write/_lseek/_sbrk 等桩，sysmem.c 提供堆
    ("Core/Src/syscalls.c", "Core/Src"),
    ("Core/Src/sysmem.c", "Core/Src"),
]

# 用到的 HAL 模块。不编译全部，缩短构建时间也减少无关告警。
# 注意真实文件名是 `stm32f1xx_hal.c` + `stm32f1xx_hal_<模块>.c`
HAL_MODULES = ["rcc", "rcc_ex", "cortex", "gpio", "gpio_ex", "uart", "i2c",
               "tim", "tim_ex", "adc", "adc_ex", "dma", "pwr"]


def _af_items(plan) -> List[Tuple[str, str, str, Optional[str], str]]:
    """从外设计划里取出「需要配成复用/模拟」的引脚：(端口, 脚号, 模式, 上拉, 说明)。"""
    items: List[Tuple[str, str, str, Optional[str], str]] = []

    def add(pin, mode, pull, speed, note):
        if pin is None:
            return
        pp = parse_port_pin(getattr(pin, "semantic_name", None))
        if not pp:
            return
        items.append((pp[0], str(pp[1]), mode, pull, note))

    for name, u in (plan.usarts or {}).items():
        add(getattr(u, "tx", None), "GPIO_MODE_AF_PP", "GPIO_NOPULL", "GPIO_SPEED_FREQ_HIGH",
            f"{name}_TX")
        # RX 在 F1 上配成浮空/上拉输入（不是 AF），这是参考手册的要求
        add(getattr(u, "rx", None), "GPIO_MODE_INPUT", "GPIO_PULLUP", None, f"{name}_RX")

    for name, i in (plan.i2cs or {}).items():
        add(getattr(i, "scl", None), "GPIO_MODE_AF_OD", "GPIO_NOPULL", "GPIO_SPEED_FREQ_HIGH",
            f"{name}_SCL")
        add(getattr(i, "sda", None), "GPIO_MODE_AF_OD", "GPIO_NOPULL", "GPIO_SPEED_FREQ_HIGH",
            f"{name}_SDA")

    for tname, chans in (plan.timers or {}).items():
        for c in chans:
            add(getattr(c, "pin", None), "GPIO_MODE_AF_PP", "GPIO_NOPULL",
                "GPIO_SPEED_FREQ_HIGH", f"{tname}_CH{c.channel}")

    adc = getattr(plan, "adc", None)
    for ch in (getattr(adc, "channels", None) or []):
        add(getattr(ch, "pin", ch), "GPIO_MODE_ANALOG", "GPIO_NOPULL", None, "ADC")
    return items


def emit_periph_gpio(plan) -> str:
    """生成 `MX_Periph_GPIO_Init()`：把外设占用的脚配成 AF / 模拟。"""
    items = _af_items(plan)
    if not items:
        return ("/* 没有检测到需要复用配置的外设引脚 */\n"
                "static void MX_Periph_GPIO_Init(void)\n{\n}\n")

    ports = sorted({p for p, *_ in items})

    # 外设自己的时钟也必须开：HAL_xxx_Init 会调弱函数 HAL_xxx_MspInit，
    # CubeMX 工程里那是它负责的事。我们没复制 mspInit，就必须在这里补上——
    # 否则是往"时钟没开"的寄存器写配置：不报错、不工作、串口一个字都不发。
    clocks: List[str] = ["__HAL_RCC_AFIO_CLK_ENABLE();"]
    for name in (plan.usarts or {}):
        clocks.append(f"__HAL_RCC_{name}_CLK_ENABLE();")
    for name in (plan.i2cs or {}):
        clocks.append(f"__HAL_RCC_{name}_CLK_ENABLE();")
    for name in (plan.timers or {}):
        clocks.append(f"__HAL_RCC_{name}_CLK_ENABLE();")
    if getattr(plan, "adc", None):
        clocks.append("__HAL_RCC_ADC1_CLK_ENABLE();")

    L = ["/* 外设复用引脚配置 + 外设时钟使能 —— 少了这些，外设能初始化但不工作 */",
         "static void MX_Periph_GPIO_Init(void)",
         "{",
         "  GPIO_InitTypeDef GPIO_InitStruct = {0};",
         ""]
    for c in dict.fromkeys(clocks):        # 去重且保序
        L.append(f"  {c}")
    L.append("")
    for p in ports:
        L.append(f"  __HAL_RCC_GPIO{p}_CLK_ENABLE();")
    L.append("")
    for port, num, mode, pull, note in sorted(items, key=lambda x: (x[0], int(x[1]))):
        L.append(f"  /* P{port}{num} ← {note}（{mode}） */")
        L.append(f"  GPIO_InitStruct.Pin = GPIO_PIN_{num};")
        L.append(f"  GPIO_InitStruct.Mode = {mode};")
        L.append(f"  GPIO_InitStruct.Pull = {pull};")
        if mode != "GPIO_MODE_ANALOG":
            L.append("  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;")
        L.append(f"  HAL_GPIO_Init(GPIO{port}, &GPIO_InitStruct);")
        L.append("")
    L.append("}")
    return "\n".join(L)


SYSCLOCK = """/* HSE 8 MHz × PLL9 = 72 MHz（蓝板/最小系统的标准配置） */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLMUL = RCC_PLL_MUL9;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK
                              | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;
  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
  {
    Error_Handler();
  }
}"""


def compose_main(prj, mcu_name: str, plan, gpio_code: str, periph_code: str,
                 periph_gpio_code: str = "", board: str = "") -> str:
    """拼出 main.c。顺序：HAL → 时钟 → 外设 GPIO → GPIO → 外设 → 主循环。"""
    calls = []
    for name in (plan.usarts or {}):
        calls.append(f"  MX_{name}_UART_Init();")
    for name in (plan.i2cs or {}):
        calls.append(f"  MX_{name}_Init();")
    for name in (plan.timers or {}):
        calls.append(f"  MX_{name}_Init();")
    if getattr(plan, "adc", None):
        calls.append("  MX_ADC1_Init();")

    # 有串口就带上开机横幅：这样"生成→编译→烧录→实测"才有一条能自动判定的成功信号。
    # 没有串口的板子不生成这段，避免引出一个用不到的 printf。
    usart_names = list((plan.usarts or {}).keys())
    if usart_names:
        h = "h" + usart_names[0].lower().replace("usart", "uart")
        banner_code = f"""
#include <stdio.h>

/* printf 重定向到 {usart_names[0]}：上电打印一行，用于端到端自检 */
int __io_putchar(int ch)
{{
  HAL_UART_Transmit(&{h}, (uint8_t *)&ch, 1, HAL_MAX_DELAY);
  return ch;
}}
"""
        banner_call = (f'  printf("\\r\\n[first-light] OK mcu={mcu_name} '
                       f'pins={len(prj.pins)} periph={codegen.summarize(plan)}\\r\\n");')
    else:
        banner_code = ""
        banner_call = "  /* 没有串口，无法打印自检横幅 */"

    notes = "\n".join(f" *   - {n}" for n in (plan.notes or [])[:12])
    head = f"""/* 由 first-light 从网表自动生成
 *
 * 目标：{mcu_name}
 * 板子：{board or "(未命名)"}
 * 引脚：{len(prj.pins)} 个，器件 {len(prj.parts)} 个
 * 外设：{codegen.summarize(plan)}
 *
 * 可疑之处（工具自己标出来的，不是猜的）：
{notes or ' *   （无）'}
 *
 * 这个文件由工具生成，改它请改生成器；手工改动会在下次生成时丢失。
 */
#include "main.h"

void SystemClock_Config(void);
void Error_Handler(void);
static void MX_Periph_GPIO_Init(void);
static void MX_GPIO_Init(void);

{periph_code}
{banner_code}

{periph_gpio_code}

{SYSCLOCK}

/* 外设初始化接管过的引脚在这个函数里被排除，避免 MX_GPIO_Init 覆盖 AF 配置 */
{gpio_code}

void Error_Handler(void)
{{
  __disable_irq();
  while (1)
  {{
  }}
}}

int main(void)
{{
  HAL_Init();
  SystemClock_Config();
  MX_Periph_GPIO_Init();   /* 先配复用，再配普通 GPIO */
  MX_GPIO_Init();
{chr(10).join(calls) if calls else '  /* 网表里没有识别到外设 */'}

{banner_call}

  while (1)
  {{
    /* 业务逻辑由你填；外设已初始化并启动 */
  }}
}}
"""
    return head


MAIN_H = """#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32f1xx_hal.h"

void Error_Handler(void);

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
"""


IT_C = """/* 由 first-light 生成：只放最小必要的中断处理，不引用任何外设句柄。
 * SDK 自带的 stm32f1xx_it.c 引用了原工程的外设句柄，直接复制会链接失败，故自行生成。 */
#include "main.h"

void NMI_Handler(void) {}
void HardFault_Handler(void) { while (1) {} }
void MemManage_Handler(void) { while (1) {} }
void BusFault_Handler(void) { while (1) {} }
void UsageFault_Handler(void) { while (1) {} }
void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}

void SysTick_Handler(void)
{
  HAL_IncTick();
}
"""


def makefile(sdk_default: str) -> str:
    return f"""# 由 first-light 生成
TARGET  = app
SDK_DIR ?= {sdk_default}
BUILD   = build

C_SOURCES  = Core/Src/main.c \\
             Core/Src/stm32f1xx_it.c \\
             Core/Src/system_stm32f1xx.c \\
             Core/Src/syscalls.c \\
             Core/Src/sysmem.c
HAL_SOURCES = $(SDK_DIR)/Drivers/STM32F1xx_HAL_Driver/Src/stm32f1xx_hal.c \\
              $(addprefix $(SDK_DIR)/Drivers/STM32F1xx_HAL_Driver/Src/stm32f1xx_hal_, \\
                {' '.join(m + '.c' for m in HAL_MODULES)})
ASM_SOURCES = Core/Startup/startup_stm32f103c8tx.s

C_INCLUDES = -ICore/Inc \\
             -I$(SDK_DIR)/Drivers/STM32F1xx_HAL_Driver/Inc \\
             -I$(SDK_DIR)/Drivers/STM32F1xx_HAL_Driver/Inc/Legacy \\
             -I$(SDK_DIR)/Drivers/CMSIS/Device/ST/STM32F1xx/Include \\
             -I$(SDK_DIR)/Drivers/CMSIS/Include

CFLAGS = -mcpu=cortex-m3 -mthumb -std=gnu11 -O1 -g3 -Wall -Wextra \\
         -DUSE_HAL_DRIVER -DSTM32F103xB $(C_INCLUDES)
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8TX_FLASH.ld \\
          --specs=nano.specs -Wl,--gc-sections -Wl,-Map=$(BUILD)/$(TARGET).map

OBJECTS = $(addprefix $(BUILD)/,$(notdir $(C_SOURCES:.c=.o)))
OBJECTS += $(addprefix $(BUILD)/,$(notdir $(HAL_SOURCES:.c=.o)))
OBJECTS += $(BUILD)/startup_stm32f103c8tx.o

vpath %.c Core/Src $(SDK_DIR)/Drivers/STM32F1xx_HAL_Driver/Src
vpath %.s Core/Startup

all: $(BUILD)/$(TARGET).elf $(BUILD)/$(TARGET).hex

$(BUILD)/%.o: %.c | $(BUILD)
	arm-none-eabi-gcc -c $(CFLAGS) $< -o $@

$(BUILD)/%.o: %.s | $(BUILD)
	arm-none-eabi-gcc -c $(CFLAGS) $< -o $@

$(BUILD)/$(TARGET).elf: $(OBJECTS)
	arm-none-eabi-gcc $(OBJECTS) $(LDFLAGS) -o $@

$(BUILD)/$(TARGET).hex: $(BUILD)/$(TARGET).elf
	arm-none-eabi-objcopy -O ihex $< $@

$(BUILD):
	mkdir -p $@

clean:
	rm -rf $(BUILD)

.PHONY: all clean
"""


def emit_project(pins_path: str, sdk_dir: str, out_dir: str,
                 mcu_name: Optional[str] = None, sdk_for_makefile: Optional[str] = None,
                 use_llm: Optional[str] = None, allow_unsupported: bool = False) -> dict:
    """生成完整工程。

    `mcu_name` 不给时按网表里的器件型号自动识别；识别到的型号不支持生成（如 CH32V203）
    就**拒绝**，除非调用方显式 `allow_unsupported=True`——因为生成 STM32 代码给
    RISC-V 芯片，编得过、烧不进，比报错更浪费时间。

    `use_llm` 传厂商名则让模型参与角色判定。
    """
    pins_path = str(pins_path)
    prj = (load_netlist(pins_path) if pins_path.lower().endswith(".net")
           else load_pins_json(pins_path))

    detected, why, hard_block = detect_target(prj)
    if mcu_name:
        target = mcu_name
        target_note = f"用户指定 {mcu_name}" + (f"；网表识别：{why}" if detected != mcu_name else "")
    else:
        if detected is None:
            if hard_block and not allow_unsupported:
                raise SystemExit(
                    f"无法生成：{why}\n"
                    "如果确认要用 STM32F103 生成，加 --mcu STM32F103C8Tx 显式指定"
                    "（正确性由你负责）。")
            target, target_note = "STM32F103C8", f"⚠️ 未识别（{why}），按 STM32F103C8 生成"
        else:
            target, target_note = detected, why
    mcu_name = target
    pkg_problems = validate_package(mcu_name, prj.pins)

    mcu = mcu_pins(prj)
    if not mcu:
        raise SystemExit("没有识别到 MCU 引脚，无法生成工程")

    report = {}
    assignments = None
    if use_llm:
        assignments, banned, report = refine(prj.pins, provider=use_llm)
        assignments = [r for r in assignments if r.role != "UNKNOWN"]
        if not assignments:
            assignments = None

    plan = codegen.detect(mcu)
    claimed = codegen.claimed_pins(plan)

    gpio = codegen.emit_gpio_init(prj.pins, mcu_name=mcu_name,
                                  exclude=claimed, assignments=assignments)
    periph = codegen.emit_peripherals(prj.pins, mcu_name=mcu_name)

    out = Path(out_dir)
    (out / "Core" / "Src").mkdir(parents=True, exist_ok=True)
    (out / "Core" / "Inc").mkdir(parents=True, exist_ok=True)
    (out / "Core" / "Startup").mkdir(parents=True, exist_ok=True)

    # 从 SDK 复制启动文件、链接脚本等小文件
    copied, missing = [], []
    for rel, dest in COPY_FILES:
        src = Path(sdk_dir) / rel
        if not src.exists():
            missing.append(rel)
            continue
        d = out / dest
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, d / Path(rel).name)
        copied.append(rel)

    main_c = compose_main(prj, mcu_name, plan, gpio, periph,
                          emit_periph_gpio(plan), board=target_note)

    (out / "Core" / "Src" / "main.c").write_text(main_c, encoding="utf-8", newline="\n")
    (out / "Core" / "Inc" / "main.h").write_text(MAIN_H, encoding="utf-8", newline="\n")
    (out / "Core" / "Src" / "stm32f1xx_it.c").write_text(IT_C, encoding="utf-8", newline="\n")
    (out / "Makefile").write_text(makefile(sdk_for_makefile or sdk_dir),
                                  encoding="utf-8", newline="\n")

    return {
        "out": str(out),
        "target": mcu_name,
        "target_note": target_note,
        "package_problems": pkg_problems,
        "pins": len(prj.pins),
        "parts": len(prj.parts),
        "mcu_pins": len(mcu),
        "peripherals": codegen.summarize(plan),
        "claimed": [p.semantic_name for p in claimed],
        "copied": copied,
        "missing": missing,
        "llm": report,
    }
