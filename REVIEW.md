# 5 分钟导览（评审用）

> 目标：不看完全部 README（1,700+ 行），先知道「它是什么、怎么验、边界在哪」。

## 1. 一句话

**读嘉立创 EDA 工程 → 判引脚（占用/复用/时钟/容量）→ 生成 STM32 固件 → 源码纪律检查 → 上板 9 项验收 → 失败归因**。
解决「板子打样回来、第一次上电」那一步。不是画板工具，也不是审图工具。

## 2. 先看这三处

| 文件 | 看什么 |
|---|---|
| [README 第一屏「30 秒看懂」](README.md#30-秒看懂) | 是什么 / 一条命令 / 一条真事故 / 边界 |
| [`docs/testcases.md`](docs/testcases.md) | 验收表：411 项自动化 + **4 项明确未覆盖**（诚实标注）|
| [`docs/evidence.html`](docs/evidence.html) | 证据页（真机闭环记录、计分卡）|

## 3. 三条命令（都不联网、不需要 EDA 客户端）

```bash
python -m pytest                       # 411 passed
python scripts/demo_f103_diag.py       # 引脚表 → 识别 → 生成代码（样本 samples/f103_diag/pins.json）
python -m pytest tests/test_csrc.py -v  # 8 条源码纪律规则的回归测试（该报的报、不该报的不报；接生成物时是 lint_csrc.py --dir <生成目录>）
python scripts/verify_fix.py --before <修前> --after <修后>   # 修复验收：resolved/remaining/new + 假修复三信号
```

## 4. 亮点（每条都有证据）

- **8 条源码纪律规则**（编译能过、上板才炸）：`ISR_VECTOR_UNKNOWN` / `ISR_VAR_NOT_VOLATILE` / `TICK_CONFLICT` / `ISR_BLOCKING` / `PRINTF_NO_REDIRECT` / `PIN_MULTI_INIT` / `CLK_NOT_ENABLED` / **`UART_IRQ_NOT_ENABLED`**
  - `CLK_NOT_ENABLED` 有**真事故**背书：真机闭环第一次烧录失败 = 生成代码缺 `__HAL_RCC_TIM2_CLK_ENABLE`，编译/链接/烧录全发现不了，只有上板采样暴露
- **不假装绿灯**：`read_pins` 的不确定、`lint_csrc` 的 UNKNOWN、`verify_all` 的无板「跳过」——三处都不当通过
- **失败归因**（`diagnose`）：GEN（生成器）/ PARAM（参数）/ HW（硬件）；归因 GEN 时禁止调参数
- **多模型**：7 家厂商适配层实测 T1 4/4（DeepSeek/智谱/通义/Kimi/百度/腾讯/字节）

## 5. 边界（写死，别信“全都能”）

1. 引脚表：**STM32F103C8 + STM32F401CC**（F4 表由 CubeMX db 生成；**F4 代码生成 12-20 已适配并 gcc 编译通过（text 58,288 B），未上板**）；其它 F4 / G0 未做
2. **ESP-IDF** 生成 + 桩编译 + **真 `idf.py build` 已过**（12-20，v5.5.7 → `first_light.bin` 168,672 B）；上板未测（无 ESP32 板）
3. 多页原理图：**真实两页 `.eprj3` 已验**（12-20，`samples/two_page_f103/` + `tests/test_multipage_real.py`）；多板工程（位号重名）**不支持**
4. 非 STM32 家族（GD32/CH32…）**按设计拒绝**（`samples/555_badge` 是 CH32V203 → guard 拦截）
