# rev B：改板后的听诊器工程（STM32F103C8T6）

> 用来演示 **改板回归 `revdiff`**：和 `samples/f103_diag`（rev A）逐网络对比，看哪几个脚换了。
> **这不是真板子测出来的** —— 是一份人为构造的「改板后」引脚表（把 6 个网络换了脚），
> 用来验证 `scripts/diff_revisions.py` 能抓出漂移、并且能按新引脚表重新生成初始化。

## 相对 rev A 改了什么

| 网络 | rev A | rev B | 改动 |
|---|---|---|---|
| LED_PC13 | PC13 (pin 2) | **PB13 (pin 26)** | 灯挪了脚（PB13 无外设功能 → 按网络名判输出）|
| PWM_OUT | PA0 (pin 10) | **PA8 (pin 29)** | 从 TIM2_CH1 换到 TIM1_CH1 |
| UART1_TX / RX | PA9 / PA10 (pin 30/31) | **PA2 / PA3 (pin 12/13)** | 从 USART1 换到 USART2 |
| I2C1_SCL / SDA | PB6 / PB7 (pin 42/43) | **PB10 / PB11 (pin 21/22)** | 从 I2C1 换到 I2C2 |
| ADC_IN | PA1 (pin 11) | PA1 (pin 11) | 没动 |
| GND / 3V3 | VSS 47 / VDD 48 | 同 | 没动 |

网络名**故意不改**（还叫 UART1_TX / I2C1_SCL）——现实中改板经常这样，名字留着、脚已经变了。
所以 `revdiff` 比的是「网络 → 引脚」，不是「网络名像不像」。

## 怎么用

```bash
export PYTHONPATH=src

# 1) 逐网络 diff（有漂移 → 退出码 1）
python scripts/diff_revisions.py --a samples/f103_diag/pins.json \
                                 --b samples/f103_diag_revb/pins.json

# 2) 按 rev B 重新生成初始化
python scripts/diff_revisions.py --a samples/f103_diag/pins.json \
                                 --b samples/f103_diag_revb/pins.json \
                                 --roles samples/f103_diag_revb/roles.json \
                                 --out out/revb_init.c
```

注意：rev B 的 PWM 走 `TIM1_CH1`（PA8）—— rev A 里 `TIM3` 是给 ADC 做触发用的（`trigger_timers`），
所以 PWM 不能再占 TIM3，否则会生成两份 `MX_TIM3_Init`（这个冲突是设计 rev B 时实际踩到的）。
