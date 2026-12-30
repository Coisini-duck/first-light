# 外设积木（BLOCKS）· first-light 的可复用初始化块

> 灵感来自同赛道「灵鹊」的电路积木：**难画的电路啃一次就够，存成积木下块板直接拼**。
> first-light 不画板，它的「积木」= **从引脚表认出来后直接能用的外设初始化块**。
> 每块：识别依据 → 默认参数 → 生成的函数 → 钉子测试 → 踩过的坑。全部有测试钉住。

## 一、能力积木（codegen / peripherals）

| 积木 | 怎么认出来的 | 默认参数（都写成函数参数）| 生成 | 钉子测试 |
|---|---|---|---|---|
| **USART 串口** | 引脚功能表命中 `USARTx_TX/RX` | 115200 8N1 · Oversampling 16 · `UART_MODE_TX_RX` | `emit_usart` → `MX_USART1_UART_Init()` | `test_usart_full_duplex` / `test_usart_baud_is_parameterized` / `test_usart_half_duplex_is_flagged` |
| **TIM PWM** | 命中 `TIMx_CHy` | **1000 Hz / 50%** → 从 tim_clk 算出 PSC/ARR/CCR（72 MHz 下 PSC=1 ARR=35999 CCR=18000；高频时自动改用无预分频）| `emit_timers` → `MX_TIMx_Init()` | `test_tim_params_match_handwritten_firmware_1khz_50` / `test_tim_params_3khz_80` / `test_tim_high_freq_uses_no_prescaler` / `test_timer_trigger_50khz_matches_frequency` |
| **ADC** | 命中 `ADC1_INx` | 采样 55.5 周期 · 软件触发默认 · **多通道自动开 scan + 按 rank 排** | `emit_adc` → `MX_ADC1_Init()` | `test_adc_channel_and_rank` / `test_adc_multi_channel_ranking` / `test_adc_scan_enabled_for_multi_channel` / `test_adc_external_trigger` / `test_adc_clock_and_calibration` |
| **I2C** | 命中 `I2Cx_SCL/SDA` | 100 kHz · 7-bit · 不开双地址 · 不开 general call | `emit_i2c` → `MX_I2C1_Init()` | `test_i2c_detected_from_pin_functions` / `test_i2c_emit_defaults` / `test_i2c_speed_parameterized` |
| **GPIO** | 网络名含 `LED/EN/CS/MOSI…` → 输出（PP）；其余输入 | 依据写进注释；被外设接管的 6 个脚**不重复配置** | `emit_gpio_init` → `MX_GPIO_Init()` | `test_gpio_skips_pins_claimed_by_peripherals` 等 |

**共同的边界（写死）**：
- 查不到功能表的引脚 → 进 `unknown`，输出里点名，**不猜**（`test_gpio_only_pins_report_unknown` / `test_unknown_mcu_emits_no_code`）。
- **不生成时钟树**：注释写明「假设 SystemClock 已由 CubeMX 配好」。
- 参数全部可解释（波特率 / PWM 频率 / 采样时间都是函数入参）。

## 二、纪律积木（csrc，**8 条**「编译能过、上板才炸」）

| # | 规则码 | 抓什么 |
|---|---|---|
| 1 | `ISR_VECTOR_UNKNOWN` | 中断函数名不在向量表里（拼错一个字母 → 编译 0 错、中断永不触发）|
| 2 | `ISR_VAR_NOT_VOLATILE` | 中断里访问非 volatile 全局 |
| 3 | `TICK_CONFLICT` | HAL / FreeRTOS 工程里又调 `SysTick_Config()` |
| 4 | `ISR_BLOCKING` | 中断里阻塞延时 |
| 5 | `PRINTF_NO_REDIRECT` | 用了 printf 但没见 `fputc` / `_write` 重定向 |
| 6 | `CLK_NOT_ENABLED` | 用了外设却没开它的 RCC 时钟（☠ 真机第一次烧录失败：缺 `__HAL_RCC_TIM2_CLK_ENABLE`）|
| 7 | `UART_IRQ_NOT_ENABLED` | `HAL_UART_Receive_IT` 挂了但 USART 中断没开（☠ 反应力测试器串口没回应）|
| 8 | `PIN_MULTI_INIT` | 同一引脚在两处各初始化一次（后配的覆盖前面）|

> 附加两个 state 码（不是规则）：`SRC_UNREADABLE`（读不到文件）、`VECTOR_TABLE_MISSING`（没有该型号向量表 → 判 unknown，不按空集合乱报）。

> 修完之后还要过 `scripts/verify_fix.py`：**删函数 / 删代码 / 加抑制注释 = 假修复 → 判 `SUSPECT`**（`tests/test_verify_fix.py` 三条钉住）。

## 三、怎么用（一条命令看全部积木）

```bash
export PYTHONPATH=src
python scripts/demo_f103_diag.py    # 引脚表 → 认出 USART1 / I2C1 / TIM2 / ADC1 → 生成四块初始化
```
输出（2026-12-29 实跑）见 `examples/case-01-f103-diag/expected_output.txt`。
