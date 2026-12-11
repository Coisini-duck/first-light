"""ESP-IDF 生成：把引脚表变成能跑的 ESP32 工程。

为什么不能照搬 STM32 那套
--------------------------
STM32 的引脚功能是**焊死在硅片上的**——PA9 只能是 USART1_TX 那一小组功能，
所以"推断功能"等于"在 AF 表里选一个"。

ESP32 用的是 **GPIO 矩阵（IO MUX）**：几乎任何脚都能路由到任何外设，
功能由软件决定，引脚本身不挑。于是这里的核心问题不是"这脚能干什么"，
而是"**这脚能不能用**"：

| 脚位 | 限制 | 后果 |
|---|---|---|
| GPIO6–11 | SPI flash 专用 | 占用即无法启动，板子变砖 |
| GPIO34–39 | 只能输入 | 配成输出静默无效，灯不亮也查不出原因 |
| GPIO0/2/12/15 | strapping | 上电瞬间电平影响下载模式与 flash 电压 |
| GPIO1/3 | UART0 | 下载与日志通道，占用后可能连不上串口 |

**这些错编译器一个都不会报。** 所以生成器必须自己拦，并且把原因写进注释——
三个月后回看代码的人（很可能就是自己）需要知道"为什么这个脚被跳过了"。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ── ESP32（WROOM-32 系列）引脚约束 ───────────────────────────
FLASH_PINS = tuple(range(6, 12))          # 6,7,8,9,10,11
INPUT_ONLY = tuple(range(34, 40))         # 34–39
STRAPPING = (0, 2, 12, 15)
UART0_PINS = (1, 3)


def _reason_for(gpio: int) -> Optional[Tuple[str, str]]:
    if gpio in FLASH_PINS:
        return ("flash", "SPI flash 专用脚，占用后无法启动")
    if gpio in INPUT_ONLY:
        return ("input_only", "只能输入，没有输出能力，也无内部上下拉")
    if gpio in STRAPPING:
        return ("strapping", "启动配置脚，上电瞬间电平影响下载模式/闪存电压")
    if gpio in UART0_PINS:
        return ("uart0", "UART0 下载与日志通道，占用后可能连不上串口")
    return None


@dataclass
class EspPin:
    gpio: int
    net: str
    role: str            # OUT / IN / ADC
    pull: str            # UP / DOWN / NONE
    note: str = ""


@dataclass
class EspPlan:
    mcu: str
    pins: List[EspPin] = field(default_factory=list)
    skipped: List[Tuple[int, str, str]] = field(default_factory=list)   # gpio, net, 原因

    @property
    def ok(self) -> bool:
        """占用了 SPI flash 脚 → 固件根本起不来，这不是"提醒"级别的问题。

        原来写成 `r[0] == "flash"`：r 是 (gpio, net, why) 三元组，
        r[0] 是 GPIO 编号，永远不等于字符串，于是永远判"没问题"。
        """
        return not any("flash" in why.lower() for _, _, why in self.skipped)


# 按**词元**匹配，不用子串：子串匹配把 SENSE 命中了 EN，把 BAT_SENSE 当成输出负载。
_OUT_WORDS = {"LED", "OUT", "RELAY", "BUZZ", "BUZZER", "BEEP", "EN", "CS", "ENABLE",
              "MOTOR", "PUMP", "FAN", "LAMP"}
_IN_WORDS = {"KEY", "BTN", "BUTTON", "SW", "SWITCH", "INT", "IRQ", "DET", "LIMIT",
             "SENSOR", "BTN1"}
_ADC_WORDS = {"ADC", "POT", "ANALOG", "VBAT", "SENSE", "VOLT", "TEMP", "NTC"}


def _tokens(net: str) -> set:
    return {t for t in re.split(r"[^A-Z0-9]+", (net or "").upper()) if t}


def _hit(tokens: set, words: set) -> bool:
    """词元命中：完全相等，或「词 + 纯数字」（KEY1、LED2）。

    不用子串：LED 会命中 SLEDGE，EN 会命中 SENSE。
    也不用前缀：ENCODER 会被当成 EN（输出），而它其实是输入。
    """
    for t in tokens:
        for w in words:
            if t == w:
                return True
            if t.startswith(w) and t[len(w):].isdigit():
                return True
    return False
_GPIO_RE = re.compile(r"^(?:GPIO|IO|P)?(\d{1,2})$", re.I)


def gpio_of(pin) -> Optional[int]:
    """从引脚名里取 ESP32 GPIO 编号。只认明确写法：GPIO13 / IO13 / 13。

    ⚠️ 曾经有个"从网络名里抓数字"的兜底（UART1_TX → GPIO1），
    结果把 STM32 的 PA9 硬映射成 ESP32 的 GPIO1 —— 这是**编造映射**，
    比拒绝生成危险得多。现在认不出就返回 None，由调用方明确跳过并说明原因。
    """
    for attr in ("semantic_name", "net"):
        name = (getattr(pin, attr, "") or "").strip().upper().replace("_", "")
        m = _GPIO_RE.match(name)
        if m:
            return int(m.group(1))
    return None


_STM32_PIN = re.compile(r"^P[A-K]\d{1,2}$", re.I)


def looks_like_stm32(pin) -> bool:
    """PA9 / PC13 这种名字来自 STM32，ESP32 上没有对应关系。"""
    return bool(_STM32_PIN.match((getattr(pin, "semantic_name", "") or "").strip()))


def plan_esp32(pins, mcu: str = "ESP32") -> EspPlan:
    plan = EspPlan(mcu=mcu)
    seen: Dict[int, str] = {}
    for pin in pins:
        gpio = gpio_of(pin)
        net = (getattr(pin, "net", "") or "").strip()
        if gpio is None:
            if looks_like_stm32(pin):
                plan.skipped.append((-1, net, f"引脚名 {getattr(pin, 'semantic_name', '')} 来自 STM32，"
                                              "ESP32 无对应关系，需人工指定 GPIO 编号"))
            continue
        if gpio in seen:
            plan.skipped.append((gpio, net, f"重复出现（已由 {seen[gpio]} 占用）"))
            continue
        seen[gpio] = net or f"GPIO{gpio}"

        toks = _tokens(net)
        wants_out = _hit(toks, _OUT_WORDS)
        wants_adc = _hit(toks, _ADC_WORDS)
        wants_in = _hit(toks, _IN_WORDS)

        reason = _reason_for(gpio)
        if reason:
            code, why = reason
            # 只输入脚是**合法**的 ADC/数字输入脚（34–39 支持 ADC1），不能一刀切跳过；
            # 只有当它挂了输出性质的负载时才是真问题。
            if code == "input_only" and not wants_out:
                role = "ADC" if wants_adc else "IN"
                plan.pins.append(EspPin(gpio=gpio, net=net, role=role, pull="NONE",
                                        note="只输入脚，无内部上下拉"))
                continue
            if code == "input_only":
                plan.skipped.append((gpio, net, why + "；而该网络名像是输出负载"))
            else:
                plan.skipped.append((gpio, net, why))
            continue

        if wants_adc:
            role, pull = "ADC", "NONE"
        elif wants_in:
            role, pull = "IN", "UP"
        elif wants_out:
            role, pull = "OUT", "NONE"
        else:
            role, pull = "IN", "NONE"

        plan.pins.append(EspPin(gpio=gpio, net=net, role=role, pull=pull))
    plan.pins.sort(key=lambda p: p.gpio)
    return plan


def emit_main(plan: EspPlan) -> str:
    L: List[str] = []
    L.append("/* 由 first-light 生成 —— 引脚配置来自工程源文件，不是手抄的 */")
    L.append('#include <stdio.h>')
    L.append('#include "freertos/FreeRTOS.h"')
    L.append('#include "freertos/task.h"')
    L.append('#include "driver/gpio.h"')
    L.append("")
    if plan.skipped:
        L.append("/* 以下引脚被跳过，原因写在后面：")
        for gpio, net, why in plan.skipped:
            tag = f"GPIO{gpio:<2d}" if gpio >= 0 else "  --  "
            L.append(f" *   {tag} ({net or '-'}) — {why}")
        L.append(" */")
        L.append("")
    L.append("static void fl_gpio_init(void)")
    L.append("{")
    L.append("    gpio_config_t io = {0};")
    L.append("")
    for p in plan.pins:
        mode = {"OUT": "GPIO_MODE_OUTPUT", "IN": "GPIO_MODE_INPUT",
                "ADC": "GPIO_MODE_DISABLE"}[p.role]
        up = "GPIO_PULLUP_ENABLE" if p.pull == "UP" else "GPIO_PULLUP_DISABLE"
        down = "GPIO_PULLDOWN_ENABLE" if p.pull == "DOWN" else "GPIO_PULLDOWN_DISABLE"
        L.append(f"    /* GPIO{p.gpio} ← {p.net or '未命名'} ({p.role}) */")
        L.append(f"    io.pin_bit_mask = 1ULL << {p.gpio};")
        L.append(f"    io.mode         = {mode};")
        L.append(f"    io.pull_up_en   = {up};")
        L.append(f"    io.pull_down_en = {down};")
        L.append("    io.intr_type    = GPIO_INTR_DISABLE;")
        L.append("    gpio_config(&io);")
        L.append("")
    L.append("}")
    L.append("")
    outs = [p for p in plan.pins if p.role == "OUT"]
    L.append("void app_main(void)")
    L.append("{")
    L.append(f'    printf("[first-light] ESP32 pins={len(plan.pins)} '
             f'skipped={len(plan.skipped)}\\n");')
    L.append("    fl_gpio_init();")
    if outs:
        g = outs[0].gpio
        L.append("")
        L.append(f"    /* 心跳：GPIO{g} 每 500 ms 翻转一次，用来证明时钟与任务调度正常 */")
        L.append("    int level = 0;")
        L.append("    while (1) {")
        L.append(f"        gpio_set_level({g}, level);")
        L.append("        level = !level;")
        L.append("        vTaskDelay(pdMS_TO_TICKS(500));")
        L.append("    }")
    else:
        L.append("    /* 没有输出脚：只打印一次配置结果 */")
    L.append("}")
    return "\n".join(L) + "\n"


def emit_cmake(project_name: str = "first_light") -> str:
    return (
        "# 由 first-light 生成\n"
        "cmake_minimum_required(VERSION 3.16)\n"
        f"set(PROJECT_NAME {project_name})\n"
        "include($ENV{IDF_PATH}/tools/cmake/project.cmake)\n"
        "project(${PROJECT_NAME})\n"
    )


def emit_main_cmake() -> str:
    return 'idf_component_register(SRCS "main.c"\n                    INCLUDE_DIRS ".")\n'


def emit_sdkconfig_defaults(port: int = 1) -> str:
    return (
        "# 由 first-light 生成\n"
        "CONFIG_ESPTOOLPY_MONITOR_BAUD=115200\n"
        f"CONFIG_ESP_CONSOLE_UART_NUM={port}\n"
    )


def write(out_dir: str, pins, mcu: str = "ESP32") -> dict:
    plan = plan_esp32(pins, mcu)
    out = Path(out_dir)
    (out / "main").mkdir(parents=True, exist_ok=True)
    (out / "main" / "main.c").write_text(emit_main(plan), encoding="utf-8", newline="\n")
    (out / "main" / "CMakeLists.txt").write_text(emit_main_cmake(), encoding="utf-8", newline="\n")
    (out / "CMakeLists.txt").write_text(emit_cmake(), encoding="utf-8", newline="\n")
    (out / "sdkconfig.defaults").write_text(emit_sdkconfig_defaults(), encoding="utf-8", newline="\n")
    return {
        "out": str(out),
        "pins": len(plan.pins),
        "skipped": plan.skipped,
        "warnings": len(plan.skipped),
    }
