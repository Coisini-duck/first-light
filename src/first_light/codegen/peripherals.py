"""外设初始化代码生成：串口 / 定时器 PWM / ADC。

设计边界（和 GPIO 生成器一致）：
- **只生成参数可解释的外设**。波特率、PWM 频率、采样时间都写成函数参数，
  默认值显式写在生成代码的头部注释里，不藏。
- **引脚→外设靠 MCU 功能表**（`first_light.mcu`），不是我猜的。
  表里查不到的引脚进 `unknown`，输出里点名，不静默吞掉。
- 不生成时钟树（RCC 的 PLL 档位要人确认）。生成的函数假设调用方已经配好系统时钟，
  并在注释里写清楚这一前提。

之所以只做 F103：功能表只有这一颗芯片。换芯片时表里没数据 → 全部进 unknown →
输出一句「未支持该型号」，而不是产出一堆看起来对的错代码。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..mcu import SUPPORTED, functions_of, resolve
from ..parser.esch2 import Pin
from ..pinmap import parse_port_pin

DEFAULT_BAUD = 115200
DEFAULT_TIM_FREQ = 1000
DEFAULT_TIM_DUTY = 50


@dataclass
class UsartPlan:
    instance: str                       # "USART1"
    tx: Optional[Pin] = None
    rx: Optional[Pin] = None


@dataclass
class TimerChannel:
    timer: str                          # "TIM2"
    channel: int                        # 1..4
    pin: Optional[Pin] = None


@dataclass
class AdcPlan:
    instance: str                       # "ADC1"
    pins: List[Pin] = field(default_factory=list)   # 按 rank 顺序


@dataclass
class PeripheralPlan:
    mcu: Optional[str] = None
    usarts: Dict[str, UsartPlan] = field(default_factory=dict)
    timers: Dict[str, List[TimerChannel]] = field(default_factory=dict)
    adc: Optional[AdcPlan] = None
    unknown: List[Pin] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.usarts or self.timers or self.adc)


# ── 检测 ────────────────────────────────────────────────────────────────

def detect(pins, mcu_name: str = "STM32F103C8Tx",
           roles: Optional[Dict[str, str]] = None) -> PeripheralPlan:
    """把 MCU 引脚按功能归到 USART / TIM / ADC 三类。

    Args:
        roles: 显式指定引脚角色，如 ``{"PA0": "TIM2_CH1", "PA1": "ADC1_IN1"}``。
            **给了就严格照办**——引脚上查不到该功能会进 unknown 并写明原因，
            不做"差不多也行"的替换。这是最重要的参数：一块板子上 PA0 到底是
            PWM 输出还是 ADC 输入，靠引脚名推不出来，得由人或网表语义指定。

    不给 roles 时走启发式（串口 > 定时器 > ADC），并把"多用途引脚"记进
    ``notes``，提醒调用方可能有更合适的分工。
    """
    plan = PeripheralPlan(mcu=resolve(mcu_name))
    if plan.mcu is None:
        plan.unknown = list(pins)
        return plan

    roles = roles or {}
    for p in pins:
        pp = parse_port_pin(p.semantic_name)
        if not pp:
            plan.unknown.append(p)
            continue
        port, num = pp
        funcs = functions_of(mcu_name, port, num)
        want = roles.get(_pin_key(p))

        if not funcs:
            plan.unknown.append(p)
            if want:
                plan.notes.append(
                    f"{p.semantic_name}: 指定了 {want}，但该引脚不在功能表里"
                    f"（F103 上通常是纯 GPIO / 电源 / 调试脚）")
            continue

        if want:
            if want not in funcs:
                plan.unknown.append(p)
                plan.notes.append(
                    f"{p.semantic_name}: 指定了 {want}，但该引脚只支持 {', '.join(funcs)}")
            elif not _claim_one(plan, p, want):
                plan.unknown.append(p)
                plan.notes.append(f"{p.semantic_name}: {want} 已被同外设的其他引脚占用")
            continue

        if not _claim(plan, p, funcs):
            plan.unknown.append(p)
        else:
            others = [f for f in funcs if not _func_matches_claim(plan, p, f)]
            if others:
                plan.notes.append(
                    f"{p.semantic_name}: 按启发式归到 {_claimed_as(plan, p)}，"
                    f"它也支持 {', '.join(others)}——若不符合设计意图，用 roles 指定")
    return plan


def _pin_key(p) -> str:
    return (p.semantic_name or "").strip()


def _claimed_as(plan: PeripheralPlan, pin) -> str:
    for inst, u in plan.usarts.items():
        if u.tx is pin:
            return f"{inst}_TX"
        if u.rx is pin:
            return f"{inst}_RX"
    for timer, chans in plan.timers.items():
        for c in chans:
            if c.pin is pin:
                return f"{timer}_CH{c.channel}"
    if plan.adc and any(q is pin for q in plan.adc.pins):
        return plan.adc.instance
    return "未归类"


def _func_matches_claim(plan: PeripheralPlan, pin, func: str) -> bool:
    return _claimed_as(plan, pin).replace("_", "") == func.replace("_", "")


def _claim_one(plan: PeripheralPlan, pin, func: str) -> bool:
    """把引脚登记到**指定的那一个**功能上。"""
    if func.startswith("USART") and "_" in func:
        inst, role = func.split("_", 1)
        u = plan.usarts.setdefault(inst, UsartPlan(instance=inst))
        if role == "TX" and u.tx is None:
            u.tx = pin
            return True
        if role == "RX" and u.rx is None:
            u.rx = pin
            return True
        return False
    if func.startswith("TIM") and "_CH" in func:
        timer, ch = func.split("_CH")
        chans = plan.timers.setdefault(timer, [])
        if any(c.channel == int(ch) for c in chans):
            return False
        chans.append(TimerChannel(timer=timer, channel=int(ch), pin=pin))
        return True
    if func.startswith("ADC") and "_IN" in func:
        inst = func.split("_IN")[0]
        if plan.adc is None:
            plan.adc = AdcPlan(instance=inst)
        plan.adc.pins.append(pin)
        return True
    return False


def _claim(plan: PeripheralPlan, pin, funcs: List[str]) -> bool:
    """按优先级把一个引脚登记到某个外设；登记不上返回 False。"""
    for f in funcs:
        if f.startswith("USART") and "_" in f:
            inst, role = f.split("_", 1)
            u = plan.usarts.setdefault(inst, UsartPlan(instance=inst))
            if role == "TX" and u.tx is None:
                u.tx = pin
                return True
            if role == "RX" and u.rx is None:
                u.rx = pin
                return True
    for f in funcs:
        if f.startswith("TIM") and "_CH" in f:
            timer, ch = f.split("_CH")
            ch_num = int(ch)
            chans = plan.timers.setdefault(timer, [])
            if not any(c.channel == ch_num for c in chans):
                chans.append(TimerChannel(timer=timer, channel=ch_num, pin=pin))
                return True
    for f in funcs:
        if f.startswith("ADC") and "_IN" in f:
            inst, ch = f.split("_IN")
            if plan.adc is None:
                plan.adc = AdcPlan(instance=inst)
            if not any((q.semantic_name or "") == (pin.semantic_name or "") for q in plan.adc.pins):
                plan.adc.pins.append(pin)
                return True
    return False


# ── 生成 ────────────────────────────────────────────────────────────────

def _header(mcu_name: str) -> List[str]:
    return [
        f"/* 由 first-light 生成的**外设初始化** · 目标 {mcu_name} */",
        "/* 前提：SystemClock 已由 CubeMX 配好（本生成器不生成时钟树）。 */",
        "/* 参数默认值：串口 %d 8N1 · PWM %d Hz / %d%% · ADC 采样 55.5 周期 */"
        % (DEFAULT_BAUD, DEFAULT_TIM_FREQ, DEFAULT_TIM_DUTY),
    ]


def emit_usart(plan: PeripheralPlan, baud: int = DEFAULT_BAUD) -> str:
    if not plan.usarts:
        return ""
    L: List[str] = []
    for inst in sorted(plan.usarts):
        u = plan.usarts[inst]
        if u.tx is not None and u.rx is None:
            L.append(f"/* {inst}: 只找到 TX（{u.tx.semantic_name}），RX 缺失——请确认是否只需要单向发送。 */")
        if u.rx is not None and u.tx is None:
            L.append(f"/* {inst}: 只找到 RX（{u.rx.semantic_name}），TX 缺失——请确认是否只需要接收。 */")
        idx = inst[-1]
        L.append(f"UART_HandleTypeDef huart{idx};")
        L.append("")
        L.append(f"static void MX_{inst}_UART_Init(void)")
        L.append("{")
        L.append(f"  huart{idx}.Instance = {inst};")
        L.append(f"  huart{idx}.Init.BaudRate = {baud};")
        L.append(f"  huart{idx}.Init.WordLength = UART_WORDLENGTH_8B;")
        L.append(f"  huart{idx}.Init.StopBits = UART_STOPBITS_1;")
        L.append(f"  huart{idx}.Init.Parity = UART_PARITY_NONE;")
        L.append(f"  huart{idx}.Init.Mode = "
                 + ("UART_MODE_TX_RX;" if (u.tx and u.rx) else
                    "UART_MODE_TX;" if u.tx else "UART_MODE_RX;"))
        L.append(f"  huart{idx}.Init.HwFlowCtl = UART_HWCONTROL_NONE;")
        L.append(f"  huart{idx}.Init.OverSampling = UART_OVERSAMPLING_16;")
        L.append(f"  if (HAL_UART_Init(&huart{idx}) != HAL_OK) {{ Error_Handler(); }}")
        L.append("}")
        L.append("")
    return "\n".join(L)


def emit_timers(plan: PeripheralPlan, freq: int = DEFAULT_TIM_FREQ,
                duty: int = DEFAULT_TIM_DUTY, tim_clk_mhz: int = 72) -> str:
    """生成 PWM 初始化。ARR/CCR 按 tim_clk 与目标频率实算，不写死。"""
    if not plan.timers:
        return ""
    L: List[str] = []
    tim_clk = tim_clk_mhz * 1_000_000
    for timer in sorted(plan.timers):
        chans = sorted(plan.timers[timer], key=lambda c: c.channel)
        period = tim_clk // freq
        psc = 0
        while period > 65535 and psc < 65535:
            psc += 1
            period = tim_clk // ((psc + 1) * freq)
        ccr = max(1, period * duty // 100)
        L.append(f"/* {timer}: {freq} Hz / {duty}% → PSC={psc} ARR={period - 1} CCR={ccr}"
                 f"（{tim_clk_mhz} MHz 定时器时钟） */")
        L.append(f"TIM_HandleTypeDef h{timer.lower()};")
        L.append("")
        L.append(f"static void MX_{timer}_Init(void)")
        L.append("{")
        L.append(f"  TIM_ClockConfigTypeDef sClockSourceConfig = {{0}};")
        L.append(f"  TIM_MasterConfigTypeDef sMasterConfig = {{0}};")
        L.append(f"  TIM_OC_InitTypeDef sConfigOC = {{0}};")
        L.append("")
        L.append(f"  h{timer.lower()}.Instance = {timer};")
        L.append(f"  h{timer.lower()}.Init.Prescaler = {psc};")
        L.append(f"  h{timer.lower()}.Init.CounterMode = TIM_COUNTERMODE_UP;")
        L.append(f"  h{timer.lower()}.Init.Period = {period - 1};")
        L.append(f"  h{timer.lower()}.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;")
        L.append(f"  h{timer.lower()}.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;")
        L.append(f"  if (HAL_TIM_Base_Init(&h{timer.lower()}) != HAL_OK) {{ Error_Handler(); }}")
        L.append(f"  sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;")
        L.append(f"  if (HAL_TIM_ConfigClockSource(&h{timer.lower()}, &sClockSourceConfig) != HAL_OK) {{ Error_Handler(); }}")
        L.append(f"  if (HAL_TIM_PWM_Init(&h{timer.lower()}) != HAL_OK) {{ Error_Handler(); }}")
        L.append(f"  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;")
        L.append(f"  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;")
        L.append(f"  if (HAL_TIMEx_MasterConfigSynchronization(&h{timer.lower()}, &sMasterConfig) != HAL_OK) {{ Error_Handler(); }}")
        L.append("")
        L.append(f"  sConfigOC.OCMode = TIM_OCMODE_PWM1;")
        L.append(f"  sConfigOC.Pulse = {ccr};")
        L.append(f"  sConfigOC.OCPolarity = TIM_OCPOLARITY_HIGH;")
        L.append(f"  sConfigOC.OCFastMode = TIM_OCFAST_DISABLE;")
        for c in chans:
            label = c.pin.semantic_name if c.pin is not None else "?"
            L.append(f"  /* CH{c.channel} ← {label} */")
            L.append(f"  if (HAL_TIM_PWM_ConfigChannel(&h{timer.lower()}, &sConfigOC, TIM_CHANNEL_{c.channel}) != HAL_OK) {{ Error_Handler(); }}")
        L.append("}")
        L.append("")
        for c in chans:
            L.append(f"  /* 启动：HAL_TIM_PWM_Start(&h{timer.lower()}, TIM_CHANNEL_{c.channel}); */")
        L.append("")
    return "\n".join(L)


def emit_adc(plan: PeripheralPlan, sample_cycles: str = "ADC_SAMPLETIME_55CYCLES_5") -> str:
    if plan.adc is None or not plan.adc.pins:
        return ""
    L: List[str] = []
    inst = plan.adc.instance
    idx = inst[-1]
    L.append(f"ADC_HandleTypeDef hadc{idx};")
    L.append("")
    L.append(f"static void MX_{inst}_Init(void)")
    L.append("{")
    L.append(f"  ADC_ChannelConfTypeDef sConfig = {{0}};")
    L.append("")
    L.append(f"  hadc{idx}.Instance = {inst};")
    # 采样时间 55.5 + 转换 12.5 = 68 ADC 周期；12 MHz ADC 时钟下约 5.67 µs/次
    L.append(f"  hadc{idx}.Init.ScanConvMode = ADC_SCAN_ENABLE;")
    L.append(f"  hadc{idx}.Init.ContinuousConvMode = DISABLE;")
    L.append(f"  hadc{idx}.Init.DiscontinuousConvMode = DISABLE;")
    L.append(f"  hadc{idx}.Init.ExternalTrigConv = ADC_SOFTWARE_START;")
    L.append(f"  hadc{idx}.Init.DataAlign = ADC_DATAALIGN_RIGHT;")
    L.append(f"  hadc{idx}.Init.NbrOfConversion = {len(plan.adc.pins)};")
    L.append(f"  if (HAL_ADC_Init(&hadc{idx}) != HAL_OK) {{ Error_Handler(); }}")
    L.append("")
    for rank, pin in enumerate(plan.adc.pins, start=1):
        port, num = parse_port_pin(pin.semantic_name)
        ch = _adc_channel_of(pin, port, num)
        L.append(f"  /* rank {rank} ← {pin.semantic_name}（ADC_IN{ch}） */")
        L.append(f"  sConfig.Channel = ADC_CHANNEL_{ch};")
        L.append(f"  sConfig.Rank = ADC_REGULAR_RANK_{rank};")
        L.append(f"  sConfig.SamplingTime = {sample_cycles};")
        L.append(f"  if (HAL_ADC_ConfigChannel(&hadc{idx}, &sConfig) != HAL_OK) {{ Error_Handler(); }}")
    L.append("}")
    L.append("")
    return "\n".join(L)


def _adc_channel_of(pin, port: str, number: int) -> int:
    """从 MCU 功能表取 ADC 通道号，取不到退回「按引脚号」并留注释。"""
    for f in functions_of("STM32F103C8", port, number):
        if "_IN" in f and f.startswith("ADC"):
            return int(f.split("_IN")[1])
    return number


def emit_peripherals(pins, mcu_name: str = "STM32F103C8Tx",
                     baud: int = DEFAULT_BAUD,
                     freq: int = DEFAULT_TIM_FREQ,
                     duty: int = DEFAULT_TIM_DUTY,
                     roles: Optional[Dict[str, str]] = None) -> str:
    """一次性生成串口 + PWM + ADC 的初始化代码。

    `roles` 指定每个引脚承担什么功能（如 ``{"PA0": "TIM2_CH1"}``）；
    不指定则按启发式分工并在输出里提示。
    MCU 型号不在支持列表里时返回明确的说明，**不产出任何代码**。
    """
    plan = detect(pins, mcu_name, roles=roles)
    if plan.mcu is None:
        return ("/* 未支持该 MCU 型号：%s\n"
                "   已支持：%s\n"
                "   功能表来自数据手册，缺表时宁可不生成，也不猜引脚复用。 */\n"
                % (mcu_name, ", ".join(SUPPORTED)))

    if plan.is_empty():
        msg = "/* 该引脚集合里没有可识别的串口 / 定时器 / ADC 引脚。 */\n"
        if plan.unknown:
            names = ", ".join((p.semantic_name or "?") for p in plan.unknown)
            msg += f"/* 未识别 {len(plan.unknown)} 个引脚：{names} */\n"
        return msg

    L: List[str] = _header(mcu_name)
    L.append("")
    body = "\n".join(x for x in (emit_usart(plan, baud),
                                 emit_timers(plan, freq, duty),
                                 emit_adc(plan)) if x)
    L.append(body)
    if plan.unknown:
        names = ", ".join((p.semantic_name or "?") for p in plan.unknown)
        L.append(f"/* 未识别 {len(plan.unknown)} 个引脚（未生成初始化）：{names} */")
    return "\n".join(L)


def claimed_pins(plan: PeripheralPlan) -> List[Pin]:
    """已经被外设接管的引脚——GPIO 生成器要跳过它们，免得把复用脚配成普通 IO。"""
    out: List[Pin] = []
    for u in plan.usarts.values():
        if u.tx is not None:
            out.append(u.tx)
        if u.rx is not None:
            out.append(u.rx)
    for chans in plan.timers.values():
        for c in chans:
            if c.pin is not None:
                out.append(c.pin)
    if plan.adc is not None:
        out.extend(plan.adc.pins)
    return out


def summarize(plan: PeripheralPlan) -> str:
    """一行摘要，便于 README/自检表引用。"""
    bits = []
    for inst in sorted(plan.usarts):
        u = plan.usarts[inst]
        bits.append(f"{inst}({'TX' if u.tx else ''}{'+' if u.tx and u.rx else ''}{'RX' if u.rx else ''})")
    for timer in sorted(plan.timers):
        chans = sorted(c.channel for c in plan.timers[timer])
        bits.append(f"{timer}(" + ",".join(f"CH{c}" for c in chans) + ")")
    if plan.adc:
        bits.append(f"{plan.adc.instance}({len(plan.adc.pins)} 通道)")
    return " ".join(bits) if bits else "无"
