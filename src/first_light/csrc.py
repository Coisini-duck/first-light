"""生成代码的源码级纪律检查。

为什么有这个文件
----------------
`checks.py` 查的是**引脚表配得对不对**（冲突、名实不符、总线共用）。
但还有一类事故发生在**代码层面**，引脚表完全正确却照样出事：

  · 中断里访问一个没加 `volatile` 的全局 → 优化后读到的值永远是旧的
  · 中断函数名拼错一个字母 → 编译 0 错误，中断**永不触发**，人以为是硬件坏
  · HAL 工程里再调一次 `SysTick_Config()` → 打断 HAL 时基，`HAL_Delay` 从此乱走
  · 用了 `printf` 却没重定向 → Keil 不勾 MicroLIB 就是一片空白
  · 同一个引脚在两个文件里各初始化一次 → 后初始化的把前面的模式覆盖掉

这几条来自 `wdcjx/Embedded-programming` 的 `validate_generated.py`（898 行，MIT）。
**没有直接搬那个脚本**：它是单文件、SPL 优先的独立校验器，
而我们需要的是能被生成流水线和测试直接 import 的一层。规则保留，实现重写。

一条重要约定
------------
规则只在**有把握**时报。没有 F103 向量表的型号，向量名这条**跳过并说明**，
不按空集合去比对——否则每个中断函数都会被判成"名字不存在"。
（与 `checks.py` 里 `has_map` 的处理保持一致：缺数据默认"不确定"，不是"报错"。）
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .checks import Finding, states

# ─────────────────────────────────────────────────────────────
# 向量表（STM32F103 中密度，startup_stm32f10x_md.s 逐项核对）
# ─────────────────────────────────────────────────────────────
_CORE_HANDLERS = {
    "NMI_Handler", "HardFault_Handler", "MemManage_Handler", "BusFault_Handler",
    "UsageFault_Handler", "SVC_Handler", "DebugMon_Handler", "PendSV_Handler",
    "SysTick_Handler",
}

F1_MD_VECTORS: Set[str] = _CORE_HANDLERS | {
    "WWDG_IRQHandler", "PVD_IRQHandler", "TAMPER_IRQHandler", "RTC_IRQHandler",
    "FLASH_IRQHandler", "RCC_IRQHandler",
    "EXTI0_IRQHandler", "EXTI1_IRQHandler", "EXTI2_IRQHandler",
    "EXTI3_IRQHandler", "EXTI4_IRQHandler",
    "DMA1_Channel1_IRQHandler", "DMA1_Channel2_IRQHandler", "DMA1_Channel3_IRQHandler",
    "DMA1_Channel4_IRQHandler", "DMA1_Channel5_IRQHandler", "DMA1_Channel6_IRQHandler",
    "DMA1_Channel7_IRQHandler",
    "ADC1_2_IRQHandler", "USB_HP_CAN1_TX_IRQHandler", "USB_LP_CAN1_RX0_IRQHandler",
    "CAN1_RX1_IRQHandler", "CAN1_SCE_IRQHandler", "EXTI9_5_IRQHandler",
    "TIM1_BRK_IRQHandler", "TIM1_UP_IRQHandler", "TIM1_TRG_COM_IRQHandler",
    "TIM1_CC_IRQHandler", "TIM2_IRQHandler", "TIM3_IRQHandler", "TIM4_IRQHandler",
    "I2C1_EV_IRQHandler", "I2C1_ER_IRQHandler", "I2C2_EV_IRQHandler", "I2C2_ER_IRQHandler",
    "SPI1_IRQHandler", "SPI2_IRQHandler",
    "USART1_IRQHandler", "USART2_IRQHandler", "USART3_IRQHandler",
    "EXTI15_10_IRQHandler", "RTCAlarm_IRQHandler", "USBWakeUp_IRQHandler",
}

# ─────────────────────────────────────────────────────────────
# 向量表（STM32F401xB/C，startup_stm32f401xc.s 逐项核对）
# 数据源：STM32CubeF4 Drivers/CMSIS/.../Templates/gcc/startup_stm32f401xc.s（ST 官方）
# 和 F1 的差别：DMA 是 Stream 不是 Channel；TIM1 的向量合并成了 TIM1_BRK_TIM9 这种；
#   ADC 只有一个 ADC_IRQHandler；多了 OTG_FS / SDIO / FPU / SPI4 等。
# ─────────────────────────────────────────────────────────────
F4_F401_VECTORS: Set[str] = _CORE_HANDLERS | {
    "WWDG_IRQHandler", "PVD_IRQHandler", "TAMP_STAMP_IRQHandler", "RTC_WKUP_IRQHandler",
    "FLASH_IRQHandler", "RCC_IRQHandler", "EXTI0_IRQHandler", "EXTI1_IRQHandler",
    "EXTI2_IRQHandler", "EXTI3_IRQHandler", "EXTI4_IRQHandler", "DMA1_Stream0_IRQHandler",
    "DMA1_Stream1_IRQHandler", "DMA1_Stream2_IRQHandler", "DMA1_Stream3_IRQHandler", "DMA1_Stream4_IRQHandler",
    "DMA1_Stream5_IRQHandler", "DMA1_Stream6_IRQHandler", "ADC_IRQHandler", "EXTI9_5_IRQHandler",
    "TIM1_BRK_TIM9_IRQHandler", "TIM1_UP_TIM10_IRQHandler", "TIM1_TRG_COM_TIM11_IRQHandler", "TIM1_CC_IRQHandler",
    "TIM2_IRQHandler", "TIM3_IRQHandler", "TIM4_IRQHandler", "I2C1_EV_IRQHandler",
    "I2C1_ER_IRQHandler", "I2C2_EV_IRQHandler", "I2C2_ER_IRQHandler", "SPI1_IRQHandler",
    "SPI2_IRQHandler", "USART1_IRQHandler", "USART2_IRQHandler", "EXTI15_10_IRQHandler",
    "RTC_Alarm_IRQHandler", "OTG_FS_WKUP_IRQHandler", "DMA1_Stream7_IRQHandler", "SDIO_IRQHandler",
    "TIM5_IRQHandler", "SPI3_IRQHandler", "DMA2_Stream0_IRQHandler", "DMA2_Stream1_IRQHandler",
    "DMA2_Stream2_IRQHandler", "DMA2_Stream3_IRQHandler", "DMA2_Stream4_IRQHandler", "OTG_FS_IRQHandler",
    "DMA2_Stream5_IRQHandler", "DMA2_Stream6_IRQHandler", "DMA2_Stream7_IRQHandler", "USART6_IRQHandler",
    "I2C3_EV_IRQHandler", "I2C3_ER_IRQHandler", "FPU_IRQHandler", "SPI4_IRQHandler",
}

# ─────────────────────────────────────────────────────────────
# 向量表（STM32G030，startup_stm32g030xx.s 逐项核对）
# 数据源：STM32CubeG0 Drivers/CMSIS/.../Templates/gcc/startup_stm32g030xx.s（ST 官方）
# G0 的差别：中断合并得多（EXTI0_1 / EXTI2_3 / EXTI4_15、DMA1_Channel2_3、
#   TIM1_BRK_UP_TRG_COM），没有 TIM2/TIM4、只有 USART1/2、I2C1/2、SPI1/2、ADC1 单路。
# ─────────────────────────────────────────────────────────────
G0_G030_VECTORS: Set[str] = _CORE_HANDLERS | {
    "WWDG_IRQHandler", "FLASH_IRQHandler", "RCC_IRQHandler",
    "EXTI0_1_IRQHandler", "EXTI2_3_IRQHandler", "EXTI4_15_IRQHandler",
    "DMA1_Channel1_IRQHandler", "DMA1_Channel2_3_IRQHandler", "DMA1_Ch4_5_DMAMUX1_OVR_IRQHandler",
    "ADC1_IRQHandler", "TIM1_BRK_UP_TRG_COM_IRQHandler", "TIM1_CC_IRQHandler",
    "TIM3_IRQHandler", "TIM14_IRQHandler", "TIM16_IRQHandler", "TIM17_IRQHandler",
    "I2C1_IRQHandler", "I2C2_IRQHandler", "SPI1_IRQHandler", "SPI2_IRQHandler",
    "USART1_IRQHandler", "USART2_IRQHandler", "RTC_TAMP_IRQHandler",
}

# 家族 → 向量表；None = 没有表（跳过该条，不猜）
VECTOR_TABLES: Dict[str, Optional[Set[str]]] = {
    "f1": F1_MD_VECTORS,
    "f103": F1_MD_VECTORS,
    "stm32f103": F1_MD_VECTORS,
    "f4": F4_F401_VECTORS,
    "f401": F4_F401_VECTORS,
    "l0": None,
    "g0": G0_G030_VECTORS,
    "g030": G0_G030_VECTORS,
}

# ─────────────────────────────────────────────────────────────
# 词法
# ─────────────────────────────────────────────────────────────
FUNC_RE = re.compile(
    r"(?m)^(?:__weak\s+|static\s+|inline\s+|register\s+|extern\s+)*"
    r"[A-Za-z_]\w*[\s\*]+(?P<name>[A-Za-z_]\w*)\s*\((?P<params>[^;{}]*)\)\s*\{"
)
DECL_RE = re.compile(
    r"(?m)^(?:static\s+)?(?:const\s+)?(?P<vol>volatile\s+)?"
    r"(?:unsigned\s+|signed\s+)?(?:[A-Za-z_]\w*[\s\*]+)+"
    r"(?P<name>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*(?:=[^;\n]*)?;"
)
EXTERN_RE = re.compile(
    r"(?m)^\s*extern\s+(?:volatile\s+)?(?P<vol>volatile\s+)?"
    r"(?:unsigned\s+|signed\s+)?(?:[A-Za-z_]\w*[\s\*]+)+(?P<name>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?"
    r"\s*(?:=[^;\n]*)?;"
)
KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "return", "break",
    "continue", "sizeof", "void", "int", "char", "unsigned", "signed", "short",
    "long", "float", "double", "const", "volatile", "static", "struct", "enum",
    "typedef", "uint8_t", "uint16_t", "uint32_t", "int8_t", "int16_t", "int32_t",
}
HAL_RE = re.compile(r'#\s*include\s*"stm32f\dxx_hal\.h"|\bHAL_Init\s*\(|\bHAL_GetTick\s*\(')
RTOS_RE = re.compile(r'#\s*include\s*"(?:FreeRTOS|task|queue|semphr)\.h"|\bvTaskDelay\s*\(|\bxQueueSend\s*\(')
BLOCKING_RE = re.compile(r"\b(HAL_Delay|delay_ms|delay_us|Delay|printf|sprintf|snprintf)\s*\(")


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _match_brace(text: str, open_idx: int) -> int:
    """从 `{` 起找配对的 `}`；返回下标，找不到返回 -1。"""
    depth = 0
    for i in range(open_idx, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _functions(text: str) -> List[dict]:
    out = []
    for m in FUNC_RE.finditer(text):
        open_idx = m.end() - 1
        close_idx = _match_brace(text, open_idx)
        if close_idx == -1:
            continue
        out.append({
            "name": m.group("name"),
            "params": m.group("params"),
            "start": m.start(),
            "line": _line_of(text, m.start()),
            "body": text[open_idx + 1:close_idx],
        })
    return out


def _is_isr(name: str, params: str = "") -> bool:
    if name == "Error_Handler":
        return False
    if name.endswith("_IRQHandler"):
        return True
    if name in _CORE_HANDLERS:
        return True
    # 截断/漏字母的向量名（TIM2_IRQHandle、USART1_IRQHandlr）：
    # 只要它是某个已知向量的前缀，就当"疑似拼错的中断函数"报出来。
    # 这不是猜测——只有真前缀才命中，普通函数（NRF24L01_R_IRQ）不会。
    if "IRQ" in name and any(v.startswith(name) and v != name for v in F1_MD_VECTORS):
        return True
    return name.endswith("Handler") and params.strip() in ("", "void")


def _file_globals(text: str, funcs: Sequence[dict]) -> List[Tuple[str, bool, int]]:
    """文件级变量定义 → [(名字, 是否 volatile, 行号)]，跳过 extern。

    **跳过 HAL 句柄（*_HandleTypeDef）**：CubeMX 生成的 huart1/htim2 这类句柄被
    HAL 的 ISR（如 USART1_IRQHandler → HAL_UART_IRQHandler(&huart1)）按设计访问，
    HAL 从不把它们声明成 volatile；把它们判成"ISR 访问非 volatile 全局"会让
    每个 HAL 工程都 FAIL（实测第一次跑就误报了 huart1）。
    """
    spans = sorted((f["start"], _match_brace(text, text.index("{", f["start"]))) for f in funcs)
    spans = [(a, b) for a, b in spans if b != -1]
    out: List[Tuple[str, bool, int]] = []
    prev = 0
    for s, e in spans:
        for dm in DECL_RE.finditer(text[prev:s]):
            if dm.group(0).lstrip().startswith("extern"):
                continue
            if "HandleTypeDef" in dm.group(0):
                continue
            out.append((dm.group("name"), bool(dm.group("vol")), _line_of(text, prev + dm.start("name"))))
        prev = e + 1
    for dm in DECL_RE.finditer(text[prev:]):
        if dm.group(0).lstrip().startswith("extern"):
            continue
        if "HandleTypeDef" in dm.group(0):
            continue
        out.append((dm.group("name"), bool(dm.group("vol")), _line_of(text, prev + dm.start("name"))))
    return out


# ─────────────────────────────────────────────────────────────
# 规则
# ─────────────────────────────────────────────────────────────
def _rule_vector_unknown(name: str, text: str, funcs, family: str, out: List[Finding]) -> None:
    table = VECTOR_TABLES.get((family or "").lower())
    if table is None:
        return  # 没有该家族向量表：跳过，不猜（缺数据 ≠ 报错）
    for f in funcs:
        if not _is_isr(f["name"], f["params"]):
            continue
        if f["name"] in table:
            continue
        close = sorted((n for n in table if n.startswith(f["name"])), key=len)
        hint = f"，你是不是想写 '{close[0]}'？" if close else ""
        out.append(Finding(
            "ISR_VECTOR_UNKNOWN", "error", f"{name}:{f['line']}",
            f"函数 '{f['name']}' 像中断处理函数，但不在启动文件向量表里{hint}"
            "（拼错的向量编译不报错，中断永不触发）",
            [f"文件 {name} 第 {f['line']} 行", "判据：stm32f10x_md 启动文件向量名逐字符比对"],
        ))


def _rule_isr_volatile(name: str, text: str, funcs, out: List[Finding]) -> None:
    globals_ = _file_globals(text, funcs)
    externs = [(m.group("name"), bool(m.group("vol")), _line_of(text, m.start()))
               for m in EXTERN_RE.finditer(text)]
    if not globals_ and not externs:
        return
    for f in funcs:
        if not _is_isr(f["name"], f["params"]):
            continue
        used = set(re.findall(r"[A-Za-z_]\w*", f["body"])) - KEYWORDS
        for g_name, g_vol, g_line in globals_:
            if g_name in used and not g_vol:
                out.append(Finding(
                    "ISR_VAR_NOT_VOLATILE", "error", f"{name}:{f['line']}",
                    f"中断 '{f['name']}' 访问非 volatile 全局 '{g_name}'（定义于第 {g_line} 行）",
                    ["与中断共享的变量必须 volatile，否则优化后会读到寄存器里的旧值"],
                ))
        for e_name, e_vol, e_line in externs:
            if e_name in used and not e_vol:
                out.append(Finding(
                    "ISR_VAR_NOT_VOLATILE", "error", f"{name}:{e_line}",
                    f"extern 声明 '{e_name}' 缺 volatile，而它在中断 '{f['name']}' 里被访问",
                    ["只改定义处不够：extern 声明处也必须带 volatile，否则本文件按非 volatile 编译"],
                ))


def _rule_tick_conflict(name: str, text: str, out: List[Finding]) -> None:
    m_cfg = re.search(r"\bSysTick_Config\s*\(", text)
    if not m_cfg:
        return
    if HAL_RE.search(text):
        pos = m_cfg.start()
        out.append(Finding(
            "TICK_CONFLICT", "error", f"{name}:{_line_of(text, pos)}",
            "HAL 工程调用了 SysTick_Config()：HAL 已用 SysTick 做时基",
            ["重配 SysTick 会打断 HAL_Delay / HAL_GetTick",
             "要用额外定时器就把时基迁到 TIMx（CubeMX 里改 Timebase Source）"],
        ))
    if RTOS_RE.search(text):
        pos = m_cfg.start()
        out.append(Finding(
            "TICK_CONFLICT", "error", f"{name}:{_line_of(text, pos)}",
            "FreeRTOS 工程调用了 SysTick_Config()：SysTick 已由内核接管作 tick 源",
            ["裸机节拍（delay_init / millis / SysTick_Handler）必须整体移除",
             "任务延时应改用 vTaskDelay / osDelay"],
        ))


def _rule_isr_blocking(name: str, funcs, out: List[Finding]) -> None:
    for f in funcs:
        if not _is_isr(f["name"], f["params"]):
            continue
        for m in BLOCKING_RE.finditer(f["body"]):
            call = m.group(1)
            out.append(Finding(
                "ISR_BLOCKING", "error", f"{name}:{f['line']}",
                f"中断 '{f['name']}' 里调用了阻塞/串口输出函数 '{call}'",
                ["中断里禁止延时、printf、忙等：只置标志位，处理放主循环"],
            ))
            break  # 一个 ISR 报一次就够，不刷屏


def _rule_printf_redirect(name: str, text: str, out: List[Finding]) -> None:
    m_printf = re.search(r"\bprintf\s*\(", text)
    if not m_printf:
        return
    if re.search(r"\b(fputc|_write|__io_putchar)\b", text):
        return
    pos = m_printf.start()
    out.append(Finding(
        "PRINTF_NO_REDIRECT", "warn", f"{name}:{_line_of(text, pos)}",
        "用了 printf 但未见 fputc / _write / __io_putchar 重定向",
        ["Keil 需在 Options → Target 勾选 Use MicroLIB，并补 fputc 重定向",
         "否则串口一片空白，且不会报编译错误"],
    ))


_PIN_EXPR_RE = re.compile(r"\bGPIO_(?:Pin|PIN)_(\d+)")
_PORT_INIT_RE = re.compile(r"\b(?:HAL_)?GPIO_Init\s*\(\s*GPIO([A-H])\b")


def _pins_per_file(text: str, funcs) -> Set[Tuple[str, int]]:
    """从初始化函数体里抽出 (端口, 引脚号)。只认 Pin 赋值后紧跟 GPIO_Init 的写法。"""
    out: Set[Tuple[str, int]] = set()
    for f in funcs:
        body = f["body"]
        last_pins: List[int] = []
        events: List[Tuple[int, str, object]] = []
        for m in _PIN_EXPR_RE.finditer(body):
            events.append((m.start(), "pin", int(m.group(1))))
        for m in _PORT_INIT_RE.finditer(body):
            events.append((m.start(), "port", m.group(1)))
        for _, kind, val in sorted(events):
            if kind == "pin":
                last_pins.append(val)      # type: ignore[arg-type]
            else:
                for p in last_pins:
                    out.add((str(val), p))
                last_pins = []
    return out


_CLK_PATTERNS = [
    # (外设正则, 时钟宏名模板)
    (re.compile(r"\bTIM_HandleTypeDef\s+htim(\d+)\b|\bTIM(\d+)\s*->"), "__HAL_RCC_TIM{n}_CLK_ENABLE"),
    (re.compile(r"\bh(?:u?art|uart)(\d+)\b|\bUSART(\d+)\s*->"), "__HAL_RCC_USART{n}_CLK_ENABLE"),
    (re.compile(r"\bhadc(\d+)\b|\bADC(\d+)\s*->"), "__HAL_RCC_ADC{n}_CLK_ENABLE"),
    (re.compile(r"\bhspi(\d+)\b|\bSPI(\d+)\s*->"), "__HAL_RCC_SPI{n}_CLK_ENABLE"),
    (re.compile(r"\bhi2c(\d+)\b|\bI2C(\d+)\s*->"), "__HAL_RCC_I2C{n}_CLK_ENABLE"),
]
_GPIO_CLK_RE = re.compile(r"\bGPIO([A-H])\s*->|\bHAL_GPIO_Init\s*\(\s*GPIO([A-H])\b")
_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def _rule_clk_not_enabled(texts: Dict[str, str], out: List[Finding]) -> None:
    """用了外设却整份工程里都没有对应的 `__HAL_RCC_x_CLK_ENABLE()`。

    真机闭环第一次烧录失败的根因就是缺 `__HAL_RCC_TIM2_CLK_ENABLE`：
    编译、链接、烧录全都发现不了，只有上板采样把问题暴露出来。
    时钟使能可以写在另一个文件（CubeMX 的 msp.c 就是分开的），
    所以只在**整份工程**都没有 enable 时才报。
    """
    joined = "\n".join(texts.values())
    for fname, text in texts.items():
        code = _COMMENT_RE.sub(" ", text)
        reported: Set[str] = set()
        for rx, tmpl in _CLK_PATTERNS:
            for m in rx.finditer(code):
                n = m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else None)
                if not n:
                    continue
                macro = tmpl.format(n=n)
                if n in reported:
                    continue
                alt = macro.replace("ADC2", "ADC1") if "ADC" in macro else macro
                if macro in joined or alt in joined:
                    continue
                reported.add(n)
                out.append(Finding(
                    "CLK_NOT_ENABLED", "error", f"{fname}:{_line_of(text, code.find(m.group(0)))}",
                    f"用了外设 {m.group(0).strip()}，但整份工程里没有 {macro}()",
                    ["外设时钟没开：HAL_xxx_Init 会卡在等待，或寄存器写不进去",
                     "真机闭环第一次烧录失败的根因就是缺 __HAL_RCC_TIM2_CLK_ENABLE —— 编译/烧录都发现不了",
                     "在初始化函数里先加 __HAL_RCC_<外设>_CLK_ENABLE()（或交给 CubeMX 生成的 MSP）"],
                ))
        for m in _GPIO_CLK_RE.finditer(code):
            port = m.group(1) or m.group(2)
            macro = f"__HAL_RCC_GPIO{port}_CLK_ENABLE"
            if macro in joined or f"GPIO{port}" in reported:
                continue
            reported.add(f"GPIO{port}")
            out.append(Finding(
                "CLK_NOT_ENABLED", "error", f"{fname}:{_line_of(text, code.find(m.group(0)))}",
                f"用了 GPIO{port}，但整份工程里没有 {macro}()",
                ["GPIO 端口时钟没开：HAL_GPIO_Init 写了也不生效",
                 "先加 __HAL_RCC_GPIO" + port + "_CLK_ENABLE()（CubeMX 生成的 MX_GPIO_Init 里通常已有）"],
            ))


_UART_IT_PATTERNS = [
    re.compile(r"\bHAL_UART_Receive_IT\s*\(\s*&\s*huart(\d+)"),
    re.compile(r"\bHAL_UART_Transmit_IT\s*\(\s*&\s*huart(\d+)"),
    re.compile(r"\bHAL_UARTEx_ReceiveToIdle_IT\s*\(\s*&\s*huart(\d+)"),
]


def _rule_uart_irq_not_enabled(texts: Dict[str, str], out: List[Finding]) -> None:
    """调了 `HAL_UART_*_IT(&huartN)`，但整份工程里没有 USART{N} 的中断入口。

    2026-12-20 反应力测试器真机踩的坑：串口发 `CMD:INFO` 一点回应都没有（只有开机那句
    `BOOT:REACTION`），查半天是 **USART1 全局中断没开** —— `HAL_UART_Receive_IT` 挂上了，
    可 RXNE 中断永远进不来，回调不会被调。补 `HAL_NVIC_EnableIRQ(USART1_IRQn)` +
    `USART1_IRQHandler` 就好了。编译、烧录都发现不了。

    只要工程里出现下面任一就算「有入口」：
      · `void USART{N}_IRQHandler(` 定义（CubeMX 写在 stm32f1xx_it.c）
      · `HAL_NVIC_EnableIRQ(USART{N}_IRQn)`（CubeMX 写在 msp.c）
    """
    # 注释里提到 "USARTx_IRQHandler" 不算数（写代码的人常把名字写进注释）
    joined = "\n".join(_COMMENT_RE.sub(" ", t) for t in texts.values())
    for fname, text in texts.items():
        code = _COMMENT_RE.sub(" ", text)
        reported: Set[str] = set()
        for rx in _UART_IT_PATTERNS:
            for m in rx.finditer(code):
                n = m.group(1)
                if n in reported:
                    continue
                if (f"USART{n}_IRQHandler" in joined
                        or re.search(rf"HAL_NVIC_EnableIRQ\s*\(\s*USART{n}_IRQn\s*\)", joined)):
                    continue
                reported.add(n)
                out.append(Finding(
                    "UART_IRQ_NOT_ENABLED", "error",
                    f"{fname}:{_line_of(text, code.find(m.group(0)))}",
                    f"调了 HAL_UART_*_IT(&huart{n})，但整份工程里没有 USART{n}_IRQHandler 或 HAL_NVIC_EnableIRQ(USART{n}_IRQn)",
                    [f"USART{n} 全局中断没开：HAL_UART_Receive_IT 挂上了也永远不会进回调（RXNE 中断进不来）",
                     "真机表现：开机横幅照打（阻塞发送不受影响），发命令一点回应都没有",
                     f"补 HAL_NVIC_EnableIRQ(USART{n}_IRQn) + void USART{n}_IRQHandler(void){{ HAL_UART_IRQHandler(&huart{n}); }}"],
                ))


def _rule_pin_multi_init(per_file: Dict[str, Set[Tuple[str, int]]], out: List[Finding]) -> None:
    owners: Dict[Tuple[str, int], List[str]] = {}
    for fname, pins in per_file.items():
        for pin in pins:
            owners.setdefault(pin, []).append(fname)
    for (port, num), files in sorted(owners.items()):
        if len(files) < 2:
            continue
        out.append(Finding(
            "PIN_MULTI_INIT", "warn", f"P{port}{num}",
            f"同一引脚在 {len(files)} 个文件里各自初始化：{', '.join(sorted(files))}",
            ["复用引脚只允许一个模块做初始化，其余模块只引用",
             "否则后初始化的会把前面的模式/上拉覆盖掉，表现成'偶发失效'"],
        ))


# ─────────────────────────────────────────────────────────────
# 对外入口
# ─────────────────────────────────────────────────────────────
def lint_text(text: str, name: str = "<text>", family: str = "f1") -> List[Finding]:
    """检查单份 C 源码文本，返回问题列表（空 = 没查出问题）。"""
    out: List[Finding] = []
    if not text or not text.strip():
        return out
    funcs = _functions(text)
    _rule_vector_unknown(name, text, funcs, family, out)
    _rule_isr_volatile(name, text, funcs, out)
    _rule_tick_conflict(name, text, out)
    _rule_isr_blocking(name, funcs, out)
    _rule_printf_redirect(name, text, out)
    return out


def lint_files(paths: Iterable, family: str = "f1") -> List[Finding]:
    """检查多份文件；跨文件的「同一引脚多次初始化」在这里汇总。"""
    from pathlib import Path

    out: List[Finding] = []
    per_file: Dict[str, Set[Tuple[str, int]]] = {}
    texts: Dict[str, str] = {}
    no_table = False
    for p in paths:
        path = Path(p)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            out.append(Finding("SRC_UNREADABLE", "warn", str(path), f"无法读取：{exc}"))
            continue
        texts[path.name] = text
        out += lint_text(text, name=path.name, family=family)
        pins = _pins_per_file(text, _functions(text))
        if pins:
            per_file[path.name] = pins
        if VECTOR_TABLES.get((family or "").lower()) is None:
            no_table = True

    # printf 重定向通常写在另一个文件（usart.c 的 fputc）：
    # 单文件看必报，全工程看就不该报。这一条只能在这里做，不能放进 lint_text。
    if any(re.search(r"\b(fputc|_write|__io_putchar)\b", t) for t in texts.values()):
        out = [f for f in out if f.code != "PRINTF_NO_REDIRECT"]

    _rule_clk_not_enabled(texts, out)
    _rule_uart_irq_not_enabled(texts, out)
    _rule_pin_multi_init(per_file, out)
    if no_table:
        out.append(Finding(
            "VECTOR_TABLE_MISSING", "unknown", family or "?",
            f"没有 {family} 家族的中断向量表，向量名核对已跳过（跳过 ≠ 没问题）",
            ["已有表：F1 中密度 / F4 F401xC / G0 G030；L0 无表（还没有 L0 家族支持）"],
        ))
    return out


def summarise(findings: Sequence[Finding]) -> str:
    if not findings:
        return "源码纪律检查：未发现问题"
    st = states(findings)
    lines = [f"源码纪律检查：{st['FAIL']} FAIL / {st['RISK']} RISK / {st['UNKNOWN']} UNKNOWN"]
    lines += ["  " + str(f) for f in findings]
    return "\n".join(lines)


def report_tree(out_dir, mcu: str = "") -> str:
    """对一个生成出的工程目录做源码纪律检查（emit_project 生成后自动调用）。

    跳过 Drivers/CMSIS/Middlewares/build：那是厂商库与中间产物，不属于我们生成的代码。
    """
    from pathlib import Path

    m = (mcu or "").lower()
    if "f103" in m or "f1" in m:
        family = "f1"
    elif "f4" in m:
        family = "f4"
    elif "g0" in m:
        family = "g0"
    elif "l0" in m:
        family = "l0"
    else:
        family = "f1"
    root = Path(out_dir)
    # 厂商文件不查：Drivers/CMSIS/中间产物，以及 ST 模板自带的 system_*/syscalls/sysmem
    # （F4 的 system_stm32f4xx.c 里有 #if defined(DATA_IN_ExtSRAM) 的 GPIOD-> 代码，
    #  文本上会误报 CLK_NOT_ENABLED —— 那是被预处理器关掉的死代码）
    _vendor = {"syscalls.c", "sysmem.c"}
    files = [p for p in root.rglob("*.c")
             if not any(part in ("Drivers", "CMSIS", "Middlewares", "build")
                        for part in p.relative_to(root).parts)
             and p.name not in _vendor and not p.name.startswith("system_")]
    if not files:
        return "源码纪律检查：没有找到生成的 .c 文件（跳过）"
    return summarise(lint_files(files, family=family))
