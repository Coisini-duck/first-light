"""源码纪律检查的回归测试。

为什么这些用例必须存在
----------------------
这五条规则保护的都是**编译能过、上板才炸**的问题：
拼错的向量名、少了 volatile、SysTick 被重配、printf 没重定向、引脚重复初始化。

如果哪天有人为了"少点噪声"把某条删掉，编译和现有 320 个测试都不会红——
所以每条规则至少要有一个"该报"和一个"不该报"的用例钉住。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.csrc import lint_files, lint_text, summarise   # noqa: E402


def _codes(findings):
    return [f.code for f in findings]


# ── ① 中断访问非 volatile 全局 ─────────────────────────────
NONVOL = """
#include "stm32f1xx_hal.h"
volatile uint32_t g_tick = 0;
uint8_t g_flag = 0;

void EXTI15_10_IRQHandler(void)
{
    g_flag = 1;
}
"""

VOL_OK = """
volatile uint8_t g_flag = 0;

void EXTI15_10_IRQHandler(void)
{
    g_flag = 1;
}
"""


def test_isr_touching_nonvolatile_global_is_error():
    f = lint_text(NONVOL, "main.c")
    assert "ISR_VAR_NOT_VOLATILE" in _codes(f)
    hit = [x for x in f if x.code == "ISR_VAR_NOT_VOLATILE"][0]
    assert "g_flag" in hit.message
    assert hit.level == "error"


def test_isr_touching_volatile_global_is_clean():
    assert "ISR_VAR_NOT_VOLATILE" not in _codes(lint_text(VOL_OK, "main.c"))


def test_extern_without_volatile_is_also_flagged():
    """只改定义处不够——extern 声明处缺 volatile 同样错（这条最容易被漏）。"""
    src = """
extern uint8_t g_flag;
void EXTI0_IRQHandler(void) { g_flag = 2; }
"""
    f = lint_text(src, "it.c")
    hits = [x for x in f if x.code == "ISR_VAR_NOT_VOLATILE"]
    assert hits, "extern 声明缺 volatile 必须报"
    assert "extern" in hits[0].message


# ── ② 中断向量名拼错 ───────────────────────────────────────
def test_misspelled_vector_is_error():
    src = """
void TIM2_IRQHandle(void) { }
"""
    f = lint_text(src, "main.c", family="f1")
    assert "ISR_VECTOR_UNKNOWN" in _codes(f)
    msg = [x for x in f if x.code == "ISR_VECTOR_UNKNOWN"][0].message
    assert "TIM2_IRQHandler" in msg, "应给出正确写法提示"


def test_correct_vector_is_clean():
    src = """
void TIM2_IRQHandler(void) { }
void USART1_IRQHandler(void) { }
void SysTick_Handler(void) { }
"""
    assert "ISR_VECTOR_UNKNOWN" not in _codes(lint_text(src, "main.c", family="f1"))


def test_error_handler_is_not_treated_as_vector():
    """Error_Handler 是 HAL 惯例函数，不是向量——不能误报。"""
    src = """
void Error_Handler(void) { while (1) {} }
"""
    assert "ISR_VECTOR_UNKNOWN" not in _codes(lint_text(src, "main.c", family="f1"))


def test_unknown_family_skips_vector_rule_without_false_positive():
    """没有向量表的家族：跳过并说明，不能把每个中断都判成拼错。"""
    src = "void WWDG_IRQHandler(void) { }\n"
    f = lint_text(src, "main.c", family="l0")
    assert "ISR_VECTOR_UNKNOWN" not in _codes(f)
    assert "VECTOR_TABLE_MISSING" in _codes(lint_files_source(src))


def lint_files_source(src: str, family: str = "l0"):
    import tempfile, os
    d = tempfile.mkdtemp()
    p = os.path.join(d, "main.c")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(src)
    return lint_files([p], family=family)


# ── ③ SysTick 被重配 ───────────────────────────────────────
HAL_SYSTICK = """
#include "stm32f1xx_hal.h"
int main(void)
{
    HAL_Init();
    SysTick_Config(SystemCoreClock / 1000);
}
"""

RTOS_SYSTICK = """
#include "FreeRTOS.h"
void delay_init(void)
{
    SysTick_Config(SystemCoreClock / 1000);
}
"""


def test_hal_plus_systick_config_conflicts():
    f = lint_text(HAL_SYSTICK, "main.c")
    hits = [x for x in f if x.code == "TICK_CONFLICT"]
    assert hits and "HAL" in hits[0].message


def test_rtos_plus_systick_config_conflicts():
    hits = [x for x in lint_text(RTOS_SYSTICK, "delay.c") if x.code == "TICK_CONFLICT"]
    assert hits and "FreeRTOS" in hits[0].message


def test_systick_config_alone_is_fine():
    """裸机工程里 SysTick_Config 是正常写法，不许误报。"""
    src = """
uint32_t SystemCoreClock = 72000000;
int main(void) { SysTick_Config(SystemCoreClock / 1000); }
"""
    assert "TICK_CONFLICT" not in _codes(lint_text(src, "main.c"))


# ── ④ printf 没重定向 ─────────────────────────────────────
def test_printf_without_redirect_warns():
    src = '#include <stdio.h>\nvoid f(void) { printf("hi"); }\n'
    hits = [x for x in lint_text(src, "main.c") if x.code == "PRINTF_NO_REDIRECT"]
    assert hits and hits[0].level == "warn"
    assert "MicroLIB" in hits[0].evidence[0]


def test_printf_with_fputc_is_clean():
    src = '#include <stdio.h>\nint fputc(int c, FILE *f) { return c; }\nvoid g(void) { printf("hi"); }\n'
    assert "PRINTF_NO_REDIRECT" not in _codes(lint_text(src, "main.c"))


# ── ⑤ 中断里调阻塞函数 ────────────────────────────────────
def test_delay_inside_isr_is_error():
    src = """
void EXTI0_IRQHandler(void)
{
    HAL_Delay(10);
}
"""
    assert "ISR_BLOCKING" in _codes(lint_text(src, "main.c"))


def test_delay_outside_isr_is_clean():
    src = """
void loop(void) { HAL_Delay(10); }
"""
    assert "ISR_BLOCKING" not in _codes(lint_text(src, "main.c"))


# ── ⑥ 跨文件重复初始化同一引脚 ────────────────────────────
A_INIT = """
void MX_GPIO_Init(void)
{
    GPIO_InitTypeDef i = {0};
    i.Pin = GPIO_PIN_0;
    HAL_GPIO_Init(GPIOA, &i);
}
"""
B_INIT = """
void KEY_Init(void)
{
    GPIO_InitTypeDef i = {0};
    i.Pin = GPIO_PIN_0;
    HAL_GPIO_Init(GPIOA, &i);
}
"""


def test_same_pin_in_two_files_is_flagged(tmp_path):
    (tmp_path / "gpio.c").write_text(A_INIT, encoding="utf-8")
    (tmp_path / "key.c").write_text(B_INIT, encoding="utf-8")
    f = lint_files([tmp_path / "gpio.c", tmp_path / "key.c"], family="f1")
    hits = [x for x in f if x.code == "PIN_MULTI_INIT"]
    assert hits, "两个文件初始化 PA0 必须报"
    assert "PA0" in hits[0].target


def test_same_pin_twice_in_one_file_is_not_flagged(tmp_path):
    src = A_INIT + "\nvoid again(void)\n{\n    GPIO_InitTypeDef i = {0};\n    i.Pin = GPIO_PIN_0;\n    HAL_GPIO_Init(GPIOA, &i);\n}\n"
    (tmp_path / "gpio.c").write_text(src, encoding="utf-8")
    assert "PIN_MULTI_INIT" not in _codes(lint_files([tmp_path / "gpio.c"], family="f1"))


# ── 杂项 ─────────────────────────────────────────────────
def test_printf_redirect_in_another_file_suppresses_warning(tmp_path):
    """fputc 写在 usart.c、printf 写在 main.c：全工程看不该报（这条踩过一次误报）。"""
    (tmp_path / "main.c").write_text('#include <stdio.h>\nvoid f(void){ printf("hi"); }\n', encoding="utf-8")
    (tmp_path / "usart.c").write_text(
        'int fputc(int c, FILE *f){ return c; }\n', encoding="utf-8")
    f = lint_files([tmp_path / "main.c", tmp_path / "usart.c"], family="f1")
    assert "PRINTF_NO_REDIRECT" not in _codes(f)


def test_empty_source_is_clean():
    assert lint_text("", "empty.c") == []


def test_summarise_mentions_counts():
    f = lint_text(NONVOL, "main.c")
    assert "FAIL" in summarise(f)
    assert summarise([]) == "源码纪律检查：未发现问题"


def test_hal_handle_in_isr_is_not_flagged(tmp_path):
    """HAL 句柄（UART_HandleTypeDef huart1）被 HAL 的 ISR 按设计访问，不能报。"""
    src = """
UART_HandleTypeDef huart1;
void USART1_IRQHandler(void)
{
    HAL_UART_IRQHandler(&huart1);
}
"""
    f = lint_text(src, "main.c")
    assert "ISR_VAR_NOT_VOLATILE" not in [x.code for x in f], \
        "HAL 句柄不是普通全局——CubeMX 从不声明成 volatile，报了就是每个 HAL 工程都 FAIL"


def test_report_tree_scans_generated_project(tmp_path):
    """emit_project 生成后要自动跑这层：目录里 .c 被扫到、结论可读。"""
    from first_light.csrc import report_tree
    (tmp_path / "Core" / "Src").mkdir(parents=True)
    (tmp_path / "Core" / "Src" / "main.c").write_text(NONVOL, encoding="utf-8")
    rep = report_tree(tmp_path, "STM32F103C8")
    assert "ISR_VAR_NOT_VOLATILE" in rep


def test_report_tree_skips_vendor_and_build_dirs(tmp_path):
    """Drivers/CMSIS/build 里的厂商代码不参与纪律检查（否则全是误报）。"""
    from first_light.csrc import report_tree
    (tmp_path / "Core" / "Src").mkdir(parents=True)
    (tmp_path / "Core" / "Src" / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    (tmp_path / "Drivers" / "STM32F1xx_HAL_Driver" / "Src").mkdir(parents=True)
    (tmp_path / "Drivers" / "STM32F1xx_HAL_Driver" / "Src" / "x.c").write_text(NONVOL, encoding="utf-8")
    rep = report_tree(tmp_path, "STM32F103C8")
    assert "ISR_VAR_NOT_VOLATILE" not in rep
    assert "未发现问题" in rep


# ── 真实生成物：自己的实验代码不许被误判 ─────────────────
@pytest.mark.parametrize("fname", [
    "exp04_pwm_breath.c", "exp05_adc_pot.c", "exp06_key_exti.c",
])
def test_own_lab_code_has_no_false_positive(fname):
    p = Path(r"C:\Users\INA\AppData\Local\hermes\workspace\嵌入式\代码") / fname
    if not p.exists():
        pytest.skip("实验源码不在本机")
    findings = [x for x in lint_files([p], family="f1") if x.level == "error"]
    assert not findings, f"{fname} 被误判：{[str(x) for x in findings]}"


# ── ⑥ 外设时钟没使能（整份工程里都没有 __HAL_RCC_x_CLK_ENABLE）──
CLK_NO_UART = '''
UART_HandleTypeDef huart1;
static void MX_USART1_UART_Init(void)
{
  huart1.Instance = USART1;
  if (HAL_UART_Init(&huart1) != HAL_OK) { Error_Handler(); }
}
'''
CLK_WITH_UART = '''
UART_HandleTypeDef huart1;
static void MX_USART1_UART_Init(void)
{
  __HAL_RCC_USART1_CLK_ENABLE();
  huart1.Instance = USART1;
  if (HAL_UART_Init(&huart1) != HAL_OK) { Error_Handler(); }
}
'''


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_clk_missing_is_flagged(tmp_path):
    p = _write(tmp_path, "usart.c", CLK_NO_UART)
    f = lint_files([p], family="f1")
    assert "CLK_NOT_ENABLED" in _codes(f)
    assert any("USART1_CLK_ENABLE" in x.message for x in f if x.code == "CLK_NOT_ENABLED")


def test_clk_present_is_not_flagged(tmp_path):
    p = _write(tmp_path, "usart.c", CLK_WITH_UART)
    assert "CLK_NOT_ENABLED" not in _codes(lint_files([p], family="f1"))


def test_clk_enabled_in_another_file_is_not_flagged(tmp_path):
    """CubeMX 的 msp.c 会把时钟使能写在别的文件——整份工程里有就不报。"""
    a = _write(tmp_path, "usart.c", CLK_NO_UART)
    b = _write(tmp_path, "stm32f1xx_hal_msp.c",
               "void HAL_UART_MspInit(UART_HandleTypeDef *h) { __HAL_RCC_USART1_CLK_ENABLE(); }\n")
    assert "CLK_NOT_ENABLED" not in _codes(lint_files([a, b], family="f1"))


def test_clk_gpio_without_port_clock_is_flagged(tmp_path):
    src = """
void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
  GPIO_InitStruct.Pin = GPIO_PIN_5;
  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);
}
"""
    p = _write(tmp_path, "gpio.c", src)
    f = lint_files([p], family="f1")
    assert any(x.code == "CLK_NOT_ENABLED" and "GPIOA" in x.message for x in f)

# ── UART_IRQ_NOT_ENABLED（2026-12-20 反应力测试器真机事故背书）──────────────

UART_IT_NO_IRQ = """
void MX_USART1_UART_Init(void)
{
  __HAL_RCC_USART1_CLK_ENABLE();
  HAL_UART_Init(&huart1);
  HAL_UART_Receive_IT(&huart1, &rx_byte, 1);
}
"""


def test_uart_it_without_irq_entry_is_flagged(tmp_path):
    """HAL_UART_Receive_IT 挂了，但没中断入口 → 回调永远进不来。"""
    p = _write(tmp_path, "usart.c", UART_IT_NO_IRQ)
    f = lint_files([p], family="f1")
    hit = [x for x in f if x.code == "UART_IRQ_NOT_ENABLED"]
    assert len(hit) == 1
    assert "USART1" in hit[0].message and "huart1" in hit[0].message


def test_uart_it_with_irq_handler_is_not_flagged(tmp_path):
    src = UART_IT_NO_IRQ + """
void USART1_IRQHandler(void)
{
  HAL_UART_IRQHandler(&huart1);
}
"""
    p = _write(tmp_path, "usart.c", src)
    assert "UART_IRQ_NOT_ENABLED" not in _codes(lint_files([p], family="f1"))


def test_uart_it_with_nvic_enable_in_another_file_is_not_flagged(tmp_path):
    """CubeMX 把 NVIC 使能写在 msp.c / it.c 另一个文件里——整份工程有就算。"""
    a = _write(tmp_path, "usart.c", UART_IT_NO_IRQ)
    b = _write(tmp_path, "stm32f1xx_it.c", """
void HAL_UART_MspInit(UART_HandleTypeDef *h)
{
  HAL_NVIC_SetPriority(USART1_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(USART1_IRQn);
}
""")
    assert "UART_IRQ_NOT_ENABLED" not in _codes(lint_files([a, b], family="f1"))


def test_uart_polling_is_not_flagged(tmp_path):
    """轮询 HAL_UART_Receive 不需要中断入口，不该报。"""
    src = """
void MX_USART1_UART_Init(void)
{
  __HAL_RCC_USART1_CLK_ENABLE();
  HAL_UART_Init(&huart1);
  HAL_UART_Receive(&huart1, buf, 1, 10);
}
"""
    p = _write(tmp_path, "usart.c", src)
    assert "UART_IRQ_NOT_ENABLED" not in _codes(lint_files([p], family="f1"))


def test_uart_irq_only_reports_the_missing_one(tmp_path):
    src = """
void init(void)
{
  __HAL_RCC_USART1_CLK_ENABLE();
  __HAL_RCC_USART2_CLK_ENABLE();
  HAL_UART_Receive_IT(&huart1, &rx1, 1);
  HAL_UART_Receive_IT(&huart2, &rx2, 1);
}

void USART1_IRQHandler(void)
{
  HAL_UART_IRQHandler(&huart1);
}
"""
    p = _write(tmp_path, "usart.c", src)
    hit = [x for x in lint_files([p], family="f1") if x.code == "UART_IRQ_NOT_ENABLED"]
    assert len(hit) == 1 and "USART2" in hit[0].message

# ── F4 向量表（2026-12-20 补：startup_stm32f401xc.s，ST CubeF4 官方）──────────

def test_f4_vector_table_is_loaded():
    from first_light import csrc
    t = csrc.VECTOR_TABLES.get("f4")
    assert t
    for name in ("OTG_FS_IRQHandler", "TIM1_BRK_TIM9_IRQHandler",
                 "DMA1_Stream0_IRQHandler", "FPU_IRQHandler", "ADC_IRQHandler"):
        assert name in t, name
    assert "TIM1_BRK_IRQHandler" not in t   # F1 的写法，F4 上不存在


def test_f4_f1_style_tim_isr_name_is_flagged():
    """把 F1 的 TIM1_BRK_IRQHandler 写到 F4 → 不在向量表里（F4 是 TIM1_BRK_TIM9_IRQHandler）。"""
    src = "void TIM1_BRK_IRQHandler(void)\n{\n}\n"
    f = lint_text(src, "it.c", family="f4")
    hit = [x for x in f if x.code == "ISR_VECTOR_UNKNOWN"]
    assert hit and "TIM1_BRK_IRQHandler" in hit[0].message


def test_f4_typo_isr_name_flagged_with_hint():
    src = "void TIM2_IRQHandle(void)\n{\n}\n"
    f = lint_text(src, "it.c", family="f4")
    hit = [x for x in f if x.code == "ISR_VECTOR_UNKNOWN"]
    assert hit and "TIM2_IRQHandler" in hit[0].message


def test_f4_known_isr_no_vector_table_missing(tmp_path):
    p = _write(tmp_path, "it.c", "void USART1_IRQHandler(void)\n{\n}\n")
    f = lint_files([p], family="f4")
    assert "ISR_VECTOR_UNKNOWN" not in _codes(f)
    assert "VECTOR_TABLE_MISSING" not in _codes(f)


# ── G0 向量表（2026-12-21 补：startup_stm32g030xx.s，ST CubeG0 官方）──────────

def test_g0_vector_table_is_loaded():
    from first_light import csrc
    t = csrc.VECTOR_TABLES.get("g0")
    assert t and csrc.VECTOR_TABLES.get("g030") is t
    for name in ("TIM1_BRK_UP_TRG_COM_IRQHandler", "EXTI0_1_IRQHandler",
                 "DMA1_Channel2_3_IRQHandler", "DMA1_Ch4_5_DMAMUX1_OVR_IRQHandler",
                 "USART1_IRQHandler", "TIM14_IRQHandler", "ADC1_IRQHandler"):
        assert name in t, name
    assert "TIM2_IRQHandler" not in t        # G0 没有 TIM2
    assert "USART3_IRQHandler" not in t      # G030 只有 USART1/2
    assert "TIM1_BRK_IRQHandler" not in t    # F1 的写法


def test_g0_f1_style_isr_name_is_flagged():
    src = "void TIM1_BRK_IRQHandler(void)\n{\n}\n"
    f = lint_text(src, "it.c", family="g0")
    hit = [x for x in f if x.code == "ISR_VECTOR_UNKNOWN"]
    assert hit


def test_g0_known_isr_no_vector_table_missing(tmp_path):
    p = _write(tmp_path, "it.c", "void USART1_IRQHandler(void)\n{\n}\n")
    f = lint_files([p], family="g0")
    assert "ISR_VECTOR_UNKNOWN" not in _codes(f)
    assert "VECTOR_TABLE_MISSING" not in _codes(f)
