# 任务（prompt）

这是我板子的引脚表：`samples/f103_diag/pins.json`（从嘉立创 EDA 工程导出的 9 个引脚）。

帮我：
1. 判断每个引脚该配成什么（GPIO / USART / I2C / TIM / ADC），**认不出的直接说「未识别」，别猜**；
2. 生成 STM32F103C8 的 HAL 初始化代码（`MX_GPIO_Init` + 外设初始化）：
   - 方向按网络名判断，并把依据写成注释（例：网络名含 LED/EN/CS/MOSI → 输出）
   - 外设参数给默认值：串口 115200 8N1、PWM 1000 Hz / 50%、ADC 55.5 周期
3. 不要改引脚表；不要动时钟树（假设 SystemClock 已由 CubeMX 配好）。

对应命令：`python scripts/demo_f103_diag.py` · 输出快照：`expected_output.txt`
