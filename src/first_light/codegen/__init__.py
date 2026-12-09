"""生成 STM32 HAL 的 GPIO 初始化代码与上电自检清单。

设计取舍：
- **只生成 GPIO**。时钟树、串口、定时器这些需要人工确认参数，
  自动生成出来的 RCC 配置十有八九不是想要的那档频率，反而增加排查成本。
- 引脚方向按网络名语义判断（含 LED/EN/CTRL/OUT/SIG → 输出，其余输入），
  **判断依据会写进注释**，让人一眼看出哪条是猜的、哪条有依据。
- 生成的是可直接粘进 `main.c` 的函数体，不引入新文件，降低接入门槛。
"""
from __future__ import annotations

from typing import List

from ..pinmap import by_port, parse_port_pin
from ..pinmap.roles import assign


def _pkey(p):
    return (p.designator, p.number)


def emit_gpio_init(pins, mcu_name: str = "MCU", exclude=None, assignments=None) -> str:
    """按引脚用途生成 `MX_GPIO_Init()` 函数体。

    Args:
        exclude: 已由外设初始化接管、不该在这里重复配置的引脚
            （串口/定时器/ADC 的复用引脚）。传 `claimed_pins(plan)` 即可。
        assignments: 现成的 `List[Role]`（例如经 LLM 增强过的判定）；
            不传则现场按 禁区 → 规则 判一遍。

    三类引脚都会被明确交代，不静默丢弃：
      - 禁区（SWD/USB/OSC/BOOT/POWER/RESET）：不生成，注释说明原因；
        这些脚配成普通 GPIO 会让板子锁死或不起振
      - 无网络名：不给方向，列出来提示"读到了但判断不了"
      - 规则认不出的：按输入生成并标 `未定`，提示可接 LLM
    """
    ex = {_pkey(p) for p in (exclude or [])}
    target = [p for p in pins if _pkey(p) not in ex]

    if assignments is None:
        usable, banned, _unknown = assign(target)
    else:
        usable = list(assignments)
        banned = []

    skipped = [p for p in target if not (p.net or "").strip()
               and parse_port_pin(p.semantic_name)]
    taken = [p for p in pins if _pkey(p) in ex]

    by_p: dict = {}
    for r in usable:
        pp = parse_port_pin(r.semantic)
        if pp:
            by_p.setdefault(pp[0], {})[pp[1]] = r

    if not by_p:
        msg = ("/* 没有可用的 GPIO 引脚：未找到 MCU，"
               "或 MCU 引脚的语义名里不含端口信息（PA0/PB1…）。 */\n")
        if banned:
            msg += ("/* 另有 %d 个引脚属于禁区，按设计不生成：%s */\n"
                    % (len(banned), ", ".join(str(b) for b in banned)))
        if skipped:
            names = ", ".join(p.semantic_name for p in skipped)
            msg += ("/* 另有 %d 个端口引脚被识别到，但读不到网络名（%s），无法判断方向。\n"
                    "   检查 read-pins.js 输出的 net 字段是否有值；或改用 .net 网表输入。 */\n"
                    % (len(skipped), names))
        return msg

    L: List[str] = []
    L.append(f"/* 由 first-light 从网表自动生成 · 目标 {mcu_name} */")
    L.append("static void MX_GPIO_Init(void)")
    L.append("{")
    L.append("  GPIO_InitTypeDef GPIO_InitStruct = {0};")
    L.append("")
    for port in sorted(by_p):
        L.append(f"  __HAL_RCC_GPIO{port}_CLK_ENABLE();")
    L.append("")

    for port in sorted(by_p):
        for num in sorted(by_p[port]):
            r = by_p[port][num]
            tag = "" if r.source == "rule" else f"，{r.source}"
            if r.role == "UNKNOWN":
                tag = "，未定"
            L.append(f"  /* {r.semantic} ← {r.net}（{r.reason}{tag}） */")
            L.append("  GPIO_InitStruct.Pin = GPIO_PIN_%d;" % num)
            L.append("  GPIO_InitStruct.Mode = %s;" % r.mode)
            L.append("  GPIO_InitStruct.Pull = %s;" % r.pull)
            if "OUTPUT" in r.mode:
                L.append("  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;")
            L.append("  HAL_GPIO_Init(GPIO%s, &GPIO_InitStruct);" % port)
            L.append("")

    if taken:
        names = ", ".join(p.semantic_name for p in taken)
        L.append(f"  /* 已由外设初始化接管，此处不重复配置（{len(taken)} 个）：{names} */")
        L.append("")
    if banned:
        L.append("  /* 禁区，按设计不生成（这些脚配成 GPIO 会锁死或用不了）： */")
        for b in banned:
            L.append(f"  /*   {b.semantic} ← {b.net}：{b.role} — {b.reason} */")
        L.append("")
    if skipped:
        names = ", ".join(p.semantic_name for p in skipped)
        L.append(f"  /* 未生成（{len(skipped)} 个引脚无网络名，方向未知，不猜）：{names} */")
        L.append("")
    L.append("}")
    return "\n".join(L)


def emit_selfcheck(pins) -> str:
    """生成上电自检清单（Markdown 表）。禁区与未定引脚会被单独标注。"""
    usable, banned, _unknown = assign(pins)
    rows = []
    for r in usable:
        pp = parse_port_pin(r.semantic)
        if not pp:
            continue
        port, num = pp
        mode = {"GPIO_OUT": "输出", "GPIO_IN": "输入", "ADC": "模拟"}.get(r.role, "未定")
        action = "用万用表量电平" if mode == "输出" else "量外部是否给到电平"
        if mode == "未定":
            action = "先确认方向再上电"
        rows.append(f"| {r.semantic} | P{port}{num} | {r.net} | {mode} | {action} |")
    for b in banned:
        pp = parse_port_pin(b.semantic)
        if not pp:
            continue
        rows.append(f"| {b.semantic} | P{pp[0]}{pp[1]} | {b.net} | **禁区** | "
                    f"不要动：{b.reason} |")

    if not rows:
        return "| — | — | — | — | 未找到可用引脚 |\n"

    head = ("| 语义名 | 端口 | 网络 | 方向 | 上电后该看到什么 |\n"
            "|---|---|---|---|---|\n")
    return head + "\n".join(rows) + "\n"


# ── 外设初始化生成器（2026-12-08 新增）──────────────────────────────────
# 单独放一个模块：GPIO 与「串口/定时器/ADC」的输入都是引脚表，但
# 后者的正确性依赖 MCU 功能表，风险更高，隔离出来便于单独测试与审视。
from .peripherals import (        # noqa: E402
    AdcPlan,
    I2cPlan,
    PeripheralPlan,
    TimerChannel,
    UsartPlan,
    claimed_pins,
    detect,
    emit_adc,
    emit_i2c,
    emit_timer_trigger,
    emit_peripherals,
    emit_timers,
    emit_usart,
    summarize,
)

__all__ = [
    "emit_gpio_init", "emit_selfcheck",
    "detect", "claimed_pins", "emit_peripherals", "emit_usart", "emit_timers", "emit_adc",
    "emit_i2c", "emit_timer_trigger",
    "summarize",
    "PeripheralPlan", "UsartPlan", "TimerChannel", "AdcPlan", "I2cPlan",
]
