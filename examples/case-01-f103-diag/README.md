# 案例 01 · 引脚表 → 外设识别 → MX_GPIO_Init（离线）

**一句话**：拿 `samples/f103_diag/pins.json`（听诊器板 STM32F103C8T6 的 9 行引脚表），
判断每个引脚该配成什么，生成 HAL 初始化代码；不认识的引脚明说「未识别」，不猜。

## 输入
- `samples/f103_diag/pins.json`、`samples/f103_diag/roles.json`
- 9 个引脚：`PC13 LED_PC13` · `PA0 PWM_OUT` · `PA1 ADC_IN` · `PA9 UART1_TX` · `PA10 UART1_RX` · `PB6 I2C1_SCL` · `PB7 I2C1_SDA` · `VSS` · `VDD`

## 运行

```bash
export PYTHONPATH=src
python scripts/demo_f103_diag.py
```

## 预期结果（实测，退出码 0）

- 「识别结果」：`USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1) ADC1(1 通道)`；未识别：`PC13, VSS, VDD`
- `MX_GPIO_Init()`：只有 PC13 是 GPIO（输出推挽，依据写作注释「网络名含输出特征（LED/EN/CS/MOSI…）」）；其余 6 个引脚写明 `已由外设初始化接管，此处不重复配置`
- 另有 `MX_USART1_UART_Init()`（115200 8N1）、`MX_I2C1_Init()`（100 kHz）、`MX_TIM2_Init()`（1000 Hz / 50% → `PSC=1 ARR=35999 CCR=18000`，72 MHz 定时器时钟）

完整输出：`expected_output.txt`（5,778 字节 / 163 行，2026-12-29 实跑）
