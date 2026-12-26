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
      <型号>_FLASH.ld                   ← 自己生成（容量按型号推）
      Makefile

HAL / CMSIS 的头和源**不复制**，由 Makefile 的 `SDK_DIR` 指过去——
一个 STM32 工程里 HAL 有上百个文件，复制一份会让这个仓库变成垃圾场。
"""
from __future__ import annotations

import shutil
from math import gcd
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_TEMPLATE_DIR = Path(__file__).with_name("templates")
CRLF = chr(34) + chr(92) + "r" + chr(92) + "n" + chr(34)

from . import clock, clock_f4, codegen
from .mcu import detect_target, memory_kb, validate_package
from .mcu.family import cpu_flags, device_define, family_of
from .parser import load_netlist, load_pins_json
from .parser.ioc import load_ioc
from .pinmap import mcu_like_refs, mcu_pins, parse_port_pin
from .pinmap.roles_llm import refine

# 从 SDK 复制的小文件（启动文件、链接脚本、中断向量表这些）
COPY_FILES = [
    ("Core/Startup/startup_stm32f103c8tx.s", "Core/Startup"),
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


# ── 家族差异：文件名 / HAL 模块 / 头文件，全部按家族查这张表 ─────────────
# 只支持 F1 / F4 的代码生成；别的家族在 emit_project 里直接拒绝（不猜）。
FAMILY_GEN = {
    "F1": {
        "hal_dir": "STM32F1xx_HAL_Driver", "hal_pref": "stm32f1xx", "cmsis": "STM32F1xx",
        "hal_header": "stm32f1xx_hal.h", "startup": "startup_stm32f103c8tx.s",
        "it": "stm32f1xx_it.c", "system": "system_stm32f1xx.c", "hal_modules": HAL_MODULES,
    },
    "F4": {
        "hal_dir": "STM32F4xx_HAL_Driver", "hal_pref": "stm32f4xx", "cmsis": "STM32F4xx",
        "hal_header": "stm32f4xx_hal.h", "startup": "startup_stm32f401xc.s",
        "it": "stm32f4xx_it.c", "system": "system_stm32f4xx.c",
        "hal_modules": ["rcc", "rcc_ex", "cortex", "gpio", "uart", "i2c", "i2c_ex",
                        "tim", "tim_ex", "adc", "adc_ex", "dma", "dma_ex",
                        "pwr", "pwr_ex", "flash", "flash_ex", "exti"],
    },
}

COPY_FILES_FAMILY = {
    "F1": COPY_FILES,
    "F4": [
        ("Core/Startup/startup_stm32f401xc.s", "Core/Startup"),
        ("Core/Inc/stm32f4xx_hal_conf.h", "Core/Inc"),
        ("Core/Src/system_stm32f4xx.c", "Core/Src"),
        ("Core/Src/syscalls.c", "Core/Src"),
        ("Core/Src/sysmem.c", "Core/Src"),
    ],
}


def _af_items(plan, family: str = "F1") -> List[Tuple[str, str, str, Optional[str], str]]:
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
        if family == "F4":
            # F4 的 RX 必须走复用（AF7），配成 GPIO_MODE_INPUT 一个字节都收不到
            # （2026-12-26 真板实测：F401 上 PA10 被配成输入 → 回环 0 字节）
            add(getattr(u, "rx", None), "GPIO_MODE_AF_PP", "GPIO_NOPULL",
                "GPIO_SPEED_FREQ_HIGH", f"{name}_RX")
        else:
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


def _af_lookup(port: str, num: str, note: str) -> int:
    """F4 的复用功能号：P{port}{num} 做 {note} 要写 GPIO_AF?_{inst}。缺数据就报错，不猜 0。"""
    from .mcu import f401cc_af
    af = f401cc_af.AF.get((port, int(num)), {}).get(note)
    if af is None:
        raise ValueError(f"F4 AF 号表里没有 P{port}{num} ← {note}（src/first_light/mcu/f401cc_af.py 缺这条）")
    return af


def emit_periph_gpio(plan, family: str = "F1") -> str:
    """生成 `MX_Periph_GPIO_Init()`：把外设占用的脚配成 AF / 模拟。

    F4 必须写 `GPIO_InitStruct.Alternate = GPIO_AFx_<inst>`（F4 的 AF 号按脚×功能查表，
    F1 没有这个字段、靠 AFIO 重映射）。
    """
    items = _af_items(plan, family)
    if not items:
        return ("/* 没有检测到需要复用配置的外设引脚 */\n"
                "static void MX_Periph_GPIO_Init(void)\n{\n}\n")

    ports = sorted({p for p, *_ in items})

    # 外设自己的时钟也必须开：HAL_xxx_Init 会调弱函数 HAL_xxx_MspInit，
    # CubeMX 工程里那是它负责的事。我们没复制 mspInit，就必须在这里补上——
    # 否则是往"时钟没开"的寄存器写配置：不报错、不工作、串口一个字都不发。
    # F1 的复用要开 AFIO 时钟；F4 没有 AFIO（AF 号直接写进 GPIO_InitStruct.Alternate）
    clocks: List[str] = [] if family == "F4" else ["__HAL_RCC_AFIO_CLK_ENABLE();"]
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
        if family == "F4" and mode.startswith("GPIO_MODE_AF"):
            afnum = _af_lookup(port, num, note)
            L.append(f"  GPIO_InitStruct.Alternate = GPIO_AF{afnum}_{note.split('_')[0]};")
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



# ── 硬件回环自测（2026-12-09）──────────────────────────────────────────
# 这块板上 PA0(定时器 PWM 输出) 与 PA1(ADC 输入) 焊了短接线，
# 所以生成的固件可以自己量自己：按已知采样率采一段，数上升沿得频率，
# 用均值与摆幅得占空比，再把实测值和设计值并排打出来。
# 端到端验证因此从「打印了一行字」升级为「跑出了设计值」。
#
# 注意：这里不用 str.format 拼 C 代码——C 里的花括号会把 format 顶崩，
# 逐行拼接反而不会出错。
def pick_sample_hz(pwm_hz: int, min_per_period: int = 10) -> int:
    """选一个采样率：每个 PWM 周期至少采到 min_per_period 个点，且相位均匀扫过。

    两件事都要满足：
    1. **每周期点数足够**。固定 20 kHz 时，10 kHz 的 PWM 每周期只有 2 个点，
       边沿检测直接失效；所以采样率下限取 10×f。
    2. **相位在一个周期内均匀扫过**。20 kHz 采 2 kHz 是正好 10:1，每周期只落在
       固定的 10 个相位上，75% 会读成 80%；只做到互质（20 001 Hz）也不够，
       相位每步前进 0.0005 周期，512 点只扫过 20%，又读成 70%。
       取 fs = k·f + f/3：相位每步前进约 1/3 周期，三步扫遍整周期。

    实测：这样选之后 1000/50、3000/25、2000/75、2500/40 的读数误差都在 2% 内。
    """
    near = max(20000, min_per_period * pwm_hz)
    k = max(1, round(near / pwm_hz))
    fs = k * pwm_hz + max(1, pwm_hz // 3)
    while gcd(fs, pwm_hz) != 1:
        fs += 1
    return fs
def pick_sample_count(pwm_hz: int, fs_hz: int, min_periods: int = 10) -> int:
    """采样点数：保证窗口里至少有几个完整周期。

    固定 512 点在低频下不够用：50 Hz 的 PWM 只有 1.28 个周期，
    上升沿抓到 1 个就没了，`(edges-1)` 直接为 0，频率读成 0。
    """
    need = int(min_periods * fs_hz / max(1, pwm_hz)) + 1
    return max(512, min(8192, need))
def emit_selftest(plan, fs_hz: int = 20000, n: int = 512,
                  exp_hz: int = 1000, exp_duty: int = 50,
                  trig: str = "TIM3") -> str:
    """生成自测函数。C 代码放在 templates/selftest.c.in，这里只做占位符替换。

    不在 Python 里拼 C 字符串：花括号会和 format 打架，反斜杠又容易被各层转义吃掉。
    模板文件是唯一可信的字面内容来源。
    """
    adc = getattr(plan, "adc", None)
    if not adc:
        return "/* 无 ADC：跳过自测 */"
    inst = str(getattr(adc, "instance", "ADC1"))
    idx = inst[-1] if inst[-1].isdigit() else "1"
    tpl = (_TEMPLATE_DIR / "selftest.c.in").read_text(encoding="utf-8")
    return (tpl.replace("{{FS}}", str(fs_hz))
               .replace("{{N}}", str(n))
               .replace("{{HADC}}", "hadc" + idx)
               .replace("{{HTRIG}}", "h" + trig.lower())
               .replace("{{EXP_HZ}}", str(exp_hz))
               .replace("{{EXP_DUTY}}", str(exp_duty))
               .replace("{{FS}}", str(fs_hz)))


def pick_trigger_timer(plan) -> str:
    """挑一个空闲定时器当 ADC 触发源（优先 TIM3/TIM4）。"""
    used = set((plan.timers or {}).keys())
    for t in ("TIM3", "TIM4", "TIM1"):
        if t not in used:
            return t
    return "TIM3"


def emit_sysclock(target_mhz: int = 72, family: str = "F1", hse_mhz: float = 8.0) -> str:
    """按时钟推导结果生成 SystemClock_Config（替代原来硬编码的 ×9）。

    F1 走 clock.plan（PLLMUL）；F4 走 clock_f4.plan_f4（PLLM/N/P/Q），两套公式不同。
    """
    if family == "F4":
        ck4 = clock_f4.plan_f4(target_mhz, hse_mhz)
        tpl = (_TEMPLATE_DIR / "sysclock_f4.c.in").read_text(encoding="utf-8")
        summ = (f"SYSCLK {ck4.sysclk_mhz:g} MHz / APB1 {ck4.pclk1_mhz:g} / "
                f"APB2 {ck4.pclk2_mhz:g} / USB {ck4.usb48_mhz:g} MHz")
        return (tpl.replace("{{HSE_MHZ}}", f"{ck4.hse_mhz:g}")
                   .replace("{{M}}", str(ck4.pll_m))
                   .replace("{{N}}", str(ck4.pll_n))
                   .replace("{{P}}", str(ck4.pll_p))
                   .replace("{{Q}}", str(ck4.pll_q))
                   .replace("{{SYSCLK}}", f"{ck4.sysclk_mhz:g}")
                   .replace("{{SUMMARY}}", summ)
                   .replace("{{AHB}}", str(ck4.ahb_div))
                   .replace("{{APB1}}", str(ck4.apb1_div))
                   .replace("{{APB2}}", str(ck4.apb2_div))
                   .replace("{{LAT}}", str(ck4.latency)))
    ck = clock.plan(target_mhz)
    tpl = (_TEMPLATE_DIR / "sysclock.c.in").read_text(encoding="utf-8")
    if ck.source == "HSE":
        osc, hse, src = "HSE", "RCC_HSE_ON", "RCC_PLLSOURCE_HSE"
    else:
        osc, hse, src = "HSI", "RCC_HSI_OFF", "RCC_PLLSOURCE_HSI_DIV2"
    return (tpl.replace("{{SUMMARY}}", ck.summary())
               .replace("{{OSC_TYPE}}", osc)
               .replace("{{HSE_STATE}}", hse)
               .replace("{{PLL_SOURCE}}", src)
               .replace("{{PLL_MUL}}", str(ck.pll_mul))
               .replace("{{AHB_DIV}}", str(ck.ahb_div))
               .replace("{{APB1_DIV}}", str(ck.apb1_div))
               .replace("{{APB2_DIV}}", str(ck.apb2_div))
               .replace("{{LATENCY}}", str(ck.latency)))

def echo_body(plan, n_samp: int = 512, rx_mode: str = "irq", family: str = "F1",
              has_wave: bool = True) -> str:
    """生成主循环里的在线探针（回环 / 波形导出 / I2C 扫描）。

    横幅证明能发，自测证明跑对了，探针证明能把证据交出来：
    发 D 吐波形、发 S 扫总线，主机不用示波器也能拿到数据。
    """
    usart = list((plan.usarts or {}).keys())
    if not usart:
        return ""
    h = "h" + usart[0].lower().replace("usart", "uart")
    i2cs = list((plan.i2cs or {}).keys())
    scan_fn, scan_call = "", ""
    if i2cs:
        hi = "h" + i2cs[0].lower()
        scan_fn = chr(10).join([
            "static void probe_i2c_scan(void)",
            "{",
            "  uint32_t ack = 0, nack = 0;",
            "  for (uint16_t a = 0x08; a <= 0x77; a++) {",
            "    if (HAL_I2C_IsDeviceReady(&" + hi + ", (uint16_t)(a << 1), 1, 5) == HAL_OK) {",
            "      printf(" + chr(34) + "I2C:ACK:0x%02X" + chr(34) + " " + CRLF + ", (unsigned)a);",
            "      ack++;",
            "    } else {",
            "      nack++;",
            "    }",
            "  }",
            "  printf(" + chr(34) + "I2C:END:%lu:%lu" + chr(34) + " " + CRLF + ", (unsigned long)ack, (unsigned long)nack);",
            "}",
        ])
        scan_call = "    if (rx == 83) { probe_i2c_scan(); continue; }   /* 83 = ASCII S */"
    # 没有 ADC 就没有 g_st_buf，波形导出要换成桩，否则引用未定义缓冲编译不过
    # 2026-12-25 盲测真板抓到的 bug：**有 ADC 但 selftest=False 时同样没有 g_st_buf**
    # （g_st_buf 只在 selftest.c.in 里定义）→ 也必须换成桩。判据是「这次有没有生成自测」，
    # 不是「有没有 ADC」。
    if getattr(plan, "adc", None) and has_wave:
        dump_fn = chr(10).join([
            "static void probe_dump_wave(void)",
            "{",
            "  printf(" + chr(34) + "WAVE:" + chr(34) + ");",
            "  for (uint32_t i = 0; i < " + str(n_samp) + "u; i++) {",
            "    printf(" + chr(34) + "%u" + chr(34) + ", (unsigned)g_st_buf[i]);",
            "    if (i + 1u < " + str(n_samp) + "u) { printf(" + chr(34) + "," + chr(34) + "); }",
            "  }",
            "  printf(" + CRLF + ");",
            "}",
        ])
    else:
        dump_fn = chr(10).join([
            "static void probe_dump_wave(void)",
            "{",
            "  /* 本工程没有 ADC，自测跳过，也就没有波形缓冲 */",
            "  printf(" + chr(34) + "WAVE:none" + chr(34) + " " + CRLF + ");",
            "}",
        ])

    tpl = (_TEMPLATE_DIR / "probe.c.in").read_text(encoding="utf-8")
    probe = (tpl.replace("{{HUART}}", h)
                .replace("{{N}}", str(n_samp))
                .replace("{{SCAN_FN}}", scan_fn)
                .replace("{{SCAN_CALL}}", scan_call)
                .replace("{{DUMP_FN}}", dump_fn))

    if rx_mode == "dma":
        irq_extra = "  probe_dma_idle_handler();   /* 空闲中断：把 DMA 收到的帧搬进环形缓冲 */"
        start_fn = "probe_dma_start"
    else:
        irq_extra = ""
        start_fn = "probe_rx_start"

    irq = (_TEMPLATE_DIR / "irq_rx.c.in").read_text(encoding="utf-8")
    irq = (irq.replace("{{UART_INSTANCE}}", usart[0])
              .replace("{{IRQ_HANDLER}}", usart[0] + "_IRQHandler")
              .replace("{{IRQN}}", usart[0] + "_IRQn")
              .replace("{{IRQ_EXTRA}}", irq_extra)
              .replace("{{HUART}}", h))
    if rx_mode == "dma":
        dma = (_TEMPLATE_DIR / "dma_rx.c.in").read_text(encoding="utf-8")
        if family == "F4":
            # F4 是 Stream + Channel 两级（F1 是 Channel 一级）；HT/TC 标志用宏按 Stream 自动取
            f4_rx = {"USART1": ("DMA2_Stream2", "DMA_CHANNEL_4", "DMA2"),
                     "USART2": ("DMA1_Stream5", "DMA_CHANNEL_4", "DMA1")}
            if usart[0] not in f4_rx:
                raise ValueError(f"F4 DMA 接收只配了 {', '.join(f4_rx)} 的映射，没有 {usart[0]}")
            ch, chan, ctrl = f4_rx[usart[0]]
            extra = (f"  g_hdma_rx.Init.Channel = {chan};\n"
                     "  g_hdma_rx.Init.FIFOMode = DMA_FIFOMODE_DISABLE;\n"
                     "  g_hdma_rx.Init.FIFOThreshold = DMA_FIFO_THRESHOLD_FULL;\n"
                     "  g_hdma_rx.Init.MemBurst = DMA_MBURST_SINGLE;\n"
                     "  g_hdma_rx.Init.PeriphBurst = DMA_PBURST_SINGLE;")
            dma = (dma.replace("{{HUART}}", h)
                      .replace("{{DMA_CH}}", ch)
                      .replace("{{DMA_IRQ}}", ch + "_IRQHandler")
                      .replace("{{DMA_IRQN}}", ch + "_IRQn")
                      .replace("{{IRQN}}", usart[0] + "_IRQn")
                      .replace("{{DMA_CLK}}", f"__HAL_RCC_{ctrl}_CLK_ENABLE();")
                      .replace("{{DMA_HT_FLAG}}", "__HAL_DMA_GET_HT_FLAG_INDEX(&g_hdma_rx)")
                      .replace("{{DMA_TC_FLAG}}", "__HAL_DMA_GET_TC_FLAG_INDEX(&g_hdma_rx)")
                      .replace("{{DMA_EXTRA}}", extra))
        else:
            ch = "DMA1_Channel5" if usart[0] == "USART1" else "DMA1_Channel6"
            dma = (dma.replace("{{HUART}}", h)
                      .replace("{{DMA_CH}}", ch)
                      .replace("{{DMA_IRQ}}", ch + "_IRQHandler")
                      .replace("{{DMA_IRQN}}", ch + "_IRQn")
                      .replace("{{IRQN}}", usart[0] + "_IRQn")
                      .replace("{{DMA_CLK}}", "__HAL_RCC_DMA1_CLK_ENABLE();")
                      .replace("{{DMA_HT_FLAG}}", "DMA_FLAG_HT5")
                      .replace("{{DMA_TC_FLAG}}", "DMA_FLAG_TC5")
                      .replace("{{DMA_EXTRA}}", ""))
        # probe_dma_idle_handler 在 dma 段里定义、却在上面 irq 段的 USART 中断里被调用 → 先声明
        return ("void probe_dma_idle_handler(void);\n" + irq + chr(10) + dma + chr(10) + probe)

    return irq + chr(10) + probe

def compose_main(prj, mcu_name: str, plan, gpio_code: str, periph_code: str,
                 periph_gpio_code: str = "", board: str = "",
                 selftest_code: str = "", selftest_call: str = "",
                 sysclock_code: str = "", n_samp: int = 512,
                 rx_mode: str = "irq", has_selftest: bool = False) -> str:
    """拼出 main.c。顺序：HAL → 时钟 → 外设 GPIO → GPIO → 外设 → 主循环。"""
    calls = []
    for name in (plan.usarts or {}):
        calls.append(f"  MX_{name}_UART_Init();")
    for name in (plan.i2cs or {}):
        calls.append(f"  MX_{name}_Init();")
    for name, chans in (plan.timers or {}).items():
        calls.append(f"  MX_{name}_Init();")
        # emit_timers 只把启动语句写成注释（那是给"复制片段"场景用的），
        # 完整工程里必须真的启动，否则 PWM 输出一直是低电平。
        for ch in chans:
            calls.append(f"  HAL_TIM_PWM_Start(&h{name.lower()}, TIM_CHANNEL_{ch.channel});")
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
    echo = echo_body(plan, n_samp, rx_mode,
                     family="F4" if "f4" in (mcu_name or "").lower() else "F1",
                     has_wave=has_selftest)
    echo_poll = 'probe_poll();' if echo else ''
    _fn = 'probe_dma_start' if rx_mode == 'dma' else 'probe_rx_start'
    echo_start = ('  ' + _fn + '();   /* 开接收 + 环形缓冲 */') if echo else ''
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
{selftest_code}
{echo}

{periph_gpio_code}

{sysclock_code or SYSCLOCK}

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
{selftest_call}
{echo_start}

  while (1)
  {{
    {echo_poll}    /* 业务逻辑由你填；外设已初始化并启动 */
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


def makefile(sdk_default: str, ld_name: str = "STM32F103C8_FLASH.ld",
             model: str = "STM32F103C8") -> str:
    # 家族的编译选项与容量宏集中取自 mcu.family，任何地方都不许再写死 cortex-m3
    fam = family_of(model) or "F1"
    g = FAMILY_GEN[fam]
    cpu = cpu_flags(model)
    dev = device_define(model)
    dev_flag = f" -D{dev}" if dev else ""
    hal_dir, pref, cmsis = g["hal_dir"], g["hal_pref"], g["cmsis"]
    hal_mods = " ".join(m + ".c" for m in g["hal_modules"])
    return f"""# 由 first-light 生成（{fam}）
TARGET  = app
SDK_DIR ?= {sdk_default}
BUILD   = build

C_SOURCES  = Core/Src/main.c \\
             Core/Src/{g["it"]} \\
             Core/Src/{g["system"]} \\
             Core/Src/syscalls.c \\
             Core/Src/sysmem.c
HAL_SOURCES = $(SDK_DIR)/Drivers/{hal_dir}/Src/{pref}_hal.c \\
              $(addprefix $(SDK_DIR)/Drivers/{hal_dir}/Src/{pref}_hal_, \\
                {hal_mods})
ASM_SOURCES = Core/Startup/{g["startup"]}

C_INCLUDES = -ICore/Inc \\
             -I$(SDK_DIR)/Drivers/{hal_dir}/Inc \\
             -I$(SDK_DIR)/Drivers/{hal_dir}/Inc/Legacy \\
             -I$(SDK_DIR)/Drivers/CMSIS/Device/ST/{cmsis}/Include \\
             -I$(SDK_DIR)/Drivers/CMSIS/Include

CFLAGS = {cpu} -std=gnu11 -O1 -g3 -Wall -Wextra \\
         -DUSE_HAL_DRIVER{dev_flag} $(C_INCLUDES)
LDFLAGS = {cpu} -T{ld_name} \\
          --specs=nano.specs -Wl,--gc-sections -Wl,-Map=$(BUILD)/$(TARGET).map

OBJECTS = $(addprefix $(BUILD)/,$(notdir $(C_SOURCES:.c=.o)))
OBJECTS += $(addprefix $(BUILD)/,$(notdir $(HAL_SOURCES:.c=.o)))
OBJECTS += $(BUILD)/{g["startup"].replace(".s", ".o")}

vpath %.c Core/Src $(SDK_DIR)/Drivers/{hal_dir}/Src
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
                 use_llm: Optional[str] = None, allow_unsupported: bool = False,
                 roles: Optional[Dict[str, str]] = None, selftest: bool = False,
                 pwm_freq: int = 1000, pwm_duty: int = 50,
                 sysclk_mhz: int = 72, baud: int = 115200,
                 rx_mode: str = "irq", hse_mhz: Optional[float] = None,
                 mcu_ref: Optional[str] = None) -> dict:
    """生成完整工程。

    `mcu_name` 不给时按网表里的器件型号自动识别；识别到的型号不支持生成（如 CH32V203）
    就**拒绝**，除非调用方显式 `allow_unsupported=True`——因为生成 STM32 代码给
    RISC-V 芯片，编得过、烧不进，比报错更浪费时间。

    `use_llm` 传厂商名则让模型参与角色判定。
    """
    pins_path = str(pins_path)
    low = pins_path.lower()
    if low.endswith(".ioc"):
        prj = load_ioc(pins_path)          # CubeMX 工程
    elif low.endswith(".net"):
        prj = load_netlist(pins_path)
    else:
        prj = load_pins_json(pins_path)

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
    raw_part = (mcu_name or (prj.parts[0].parttype if prj.parts else "") or "")
    mcu_name = target
    pkg_problems = validate_package(mcu_name, prj.pins)
    # 2026-12-26 第三块真板（STM32F407ZGT6，76 器件 / 507 脚）抓到的口子：
    # 网表没有 PARTTYPE → 兜底按 STM32F103C8 → 77 条「LQFP48 未引出 PD7…PC12」照生成不误。
    # 兜底型号只是假设：封装对不上 >0 时不能默默生成，要拦住（除非显式 allow_unsupported）。
    if pkg_problems and not allow_unsupported:
        raise SystemExit(
            f"封装配不上：{len(pkg_problems)} 条（例：{pkg_problems[0]}）。\n"
            "最常见原因：网表没有器件型号（PARTTYPE 为空）→ 兜底型号只是假设、不是识别。\n"
            "确认就是这块型号 → 显式放行（emit_project(..., allow_unsupported=True) 或 CLI 对应开关），\n"
            "或者给工程补上器件型号后再生成。"
        )

    fam = family_of(mcu_name) or "F1"
    if fam not in FAMILY_GEN:
        raise SystemExit(f"暂不支持 {fam} 家族的代码生成（目前只支持 F1 / F4）—— 不猜。")
    if fam == "F4":
        if hse_mhz is None:
            hse_mhz = 25.0        # Black Pill（WeAct F401CCU6）板载 25 MHz 晶振
        if sysclk_mhz == 72:      # F4 的默认主频是 84，不是 F1 的 72
            sysclk_mhz = 84

    # 多板工程（≥2 个像 MCU 的位号，如 一块板上 两路 MCU / 两张板 拼在 一个 工程里）：
    # 不猜，必须 用 --ref 指定 生成 哪 一块（mcu_pins 本来就 支持 designator）。
    like = mcu_like_refs(prj)
    if mcu_ref is None and len(like) > 1:
        raise SystemExit(
            f"多板工程：检测到 {len(like)} 个像 MCU 的位号（{', '.join(like)}）→ 用 --ref 指定生成哪一块。\n"
            "pins.json 只有位号没有板名，不指定就会把两块板拼成一颗。")
    if mcu_ref is not None and mcu_ref not in {p.designator for p in prj.pins}:
        raise SystemExit(f"--ref {mcu_ref} 不在工程里（位号：{', '.join(sorted({p.designator for p in prj.pins})[:12])}）")
    mcu = mcu_pins(prj, mcu_ref)
    if not mcu:
        raise SystemExit("没有识别到 MCU 引脚，无法生成工程")

    report = {}
    assignments = None
    if use_llm:
        assignments, banned, report = refine(prj.pins, provider=use_llm)
        assignments = [r for r in assignments if r.role != "UNKNOWN"]
        if not assignments:
            assignments = None

    plan = codegen.detect(mcu, mcu_name=mcu_name, roles=roles)
    claimed = codegen.claimed_pins(plan)

    gpio = codegen.emit_gpio_init(prj.pins, mcu_name=mcu_name,
                                  exclude=claimed, assignments=assignments)
    if fam == "F4":
        ck4 = clock_f4.plan_f4(sysclk_mhz, hse_mhz)
        tim_clk_mhz = int(round(ck4.pclk1_mhz * (2 if ck4.apb1_div != 1 else 1)))
    else:
        ck = clock.plan(sysclk_mhz)
        # 定时器时钟 = APB1×2（APB1 分频不为 1 时），F103 定则
        tim_clk_mhz = int(round(ck.pclk1_mhz * (2 if ck.apb1_div != 1 else 1)))
    trig = pick_trigger_timer(plan) if (selftest and getattr(plan, "adc", None)) else None
    fs_hz = pick_sample_hz(pwm_freq) if trig else 0
    n_samp = pick_sample_count(pwm_freq, fs_hz) if trig else 512
    adc_trig = (trig.replace("TIM", "T") + "_TRGO") if trig else None
    periph = codegen.emit_peripherals(prj.pins, mcu_name=mcu_name, roles=roles,
                                      freq=pwm_freq, duty=pwm_duty, baud=baud,
                                      tim_clk_mhz=tim_clk_mhz,
                                      adc_trigger=adc_trig)
    if trig:
        # 触发源定时器本身也要生成并启动（TRGO=UPDATE）
        periph += chr(10) + codegen.emit_timer_trigger(trig, fs_hz, tim_clk_mhz=tim_clk_mhz)

    out = Path(out_dir)
    (out / "Core" / "Src").mkdir(parents=True, exist_ok=True)
    (out / "Core" / "Inc").mkdir(parents=True, exist_ok=True)
    (out / "Core" / "Startup").mkdir(parents=True, exist_ok=True)

    # 从 SDK 复制启动文件、链接脚本等小文件
    copied, missing = [], []
    for rel, dest in COPY_FILES_FAMILY[fam]:
        src = Path(sdk_dir) / rel
        if not src.exists():
            missing.append(rel)
            continue
        d = out / dest
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, d / Path(rel).name)
        copied.append(rel)

    # 链接脚本按型号容量生成：C6=32K / C8=64K / CB=128K
    flash_kb, ram_kb = memory_kb(raw_part, fallback=target)
    ld_name = f"{target}_FLASH.ld"
    ld_tpl = (_TEMPLATE_DIR / "flash.ld.in").read_text(encoding="utf-8")
    (out / ld_name).write_text(
        ld_tpl.replace("{{FLASH_K}}", str(flash_kb)).replace("{{RAM_K}}", str(ram_kb)),
        encoding="utf-8", newline="\n")

    st_code, st_call = "", ""
    if trig:
        st_code = emit_selftest(plan, fs_hz=fs_hz, n=n_samp, exp_hz=pwm_freq,
                                exp_duty=pwm_duty, trig=trig)
        st_call = ("  MX_" + trig + "_Init();" + chr(10)
                   + "  HAL_TIM_Base_Start(&htim" + trig[-1] + ");" + chr(10)
                   + "  selftest_run();")

    main_c = compose_main(prj, mcu_name, plan, gpio, periph,
                          emit_periph_gpio(plan, fam), board=target_note,
                          selftest_code=st_code, selftest_call=st_call,
                          sysclock_code=emit_sysclock(sysclk_mhz, fam, hse_mhz if hse_mhz else 8.0),
                          n_samp=n_samp, rx_mode=rx_mode,
                          has_selftest=bool(st_code))

    (out / "Core" / "Src" / "main.c").write_text(main_c, encoding="utf-8", newline="\n")
    (out / "Core" / "Inc" / "main.h").write_text(
        MAIN_H.replace("stm32f1xx_hal.h", FAMILY_GEN[fam]["hal_header"]), encoding="utf-8", newline="\n")
    (out / "Core" / "Src" / FAMILY_GEN[fam]["it"]).write_text(
        IT_C.replace("stm32f1xx_it.c", FAMILY_GEN[fam]["it"]), encoding="utf-8", newline="\n")
    (out / "Makefile").write_text(makefile(sdk_for_makefile or sdk_dir, ld_name, target),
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
