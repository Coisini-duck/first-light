# 真实案例：听诊器工程（STM32F103C8T6）

## 这个案例从哪来

引脚用途取自 `E:\MCU\projects\F103_Diag` —— 一台已经烧进 STM32F103C8T6 蓝板、
跑通过的串口/波形听诊器，固件版本 v4。

| 引脚 | LQFP48 引脚号 | 用途 | 网络名 |
|---|---|---|---|
| PA0 | 10 | TIM2_CH1 PWM 输出 | PWM_OUT |
| PA1 | 11 | ADC1_IN1 模拟输入 | ADC_IN |
| PA9 | 30 | USART1_TX | UART1_TX |
| PA10 | 31 | USART1_RX | UART1_RX |
| PC13 | 2 | 板载 LED | LED_PC13 |
| VSS | 47 | 地 | GND |
| VDD | 48 | 3.3V | 3V3 |

板上 PA0 与 PA1 用一根锡桥短接，构成「板子自己发方波、自己采回来」的闭环。

## 诚实边界

- `pins.json` 的**引脚用途是真实的**（来自跑通的固件），但**不是从一个 .eprj3 工程里导出的**
  —— 这块板是蓝板，没有对应的 EDA 工程。
- 格式与 `scripts/read-pins.js` 的输出同构，所以拿真实工程的导出直接替换即可。
- `roles.json` 里 PA0/PA1 的角色是**人为指定**的。这正是设计意图：
  PA0 既能当 PWM 也能当 ADC 输入，靠引脚名推不出来。

## 怎么跑

```bash
export PYTHONPATH=src
python scripts/demo_f103_diag.py            # 打印生成的代码
python scripts/check_compile_peripherals.py --project E:/MCU/projects/F103_Diag
```

## 生成的参数对不对

生成的 `MX_TIM2_Init` 与手写固件逐项一致：

| 项 | 手写固件 | 生成结果 |
|---|---|---|
| PSC | 1 | 1 |
| ARR | 35999 | 35999 |
| CCR | 18000 | 18000 |

因为两边算的是同一件事：72 MHz 下 1 kHz 周期 = 72000 个计数，超过 ARR 的 16 位上限
（65535），必须先分频 2 → 36000 个计数，占空比 50% → CCR = 18000。
