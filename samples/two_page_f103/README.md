# two_page_f103 —— 真实两页原理图（多页实测样本）

> 2026-12-20 用 `easyeda-eprj3-skill` 的 `build.js` 生成的**两页** `.eprj3`（真实工程），
> 再用嘉立创 EDA 客户端 4.1.128 + `scripts/read-pins.js` 导出 `pins.json`（52 行，13 个有网络）。
> 用来验证 first-light 的「多页」路径在**真实样本**上能过（此前只有合成表 `tests/fixtures/multipage_pins.json`）。

## 两页里有什么

| 页 | 器件 | 网络 |
|---|---|---|
| **P1** | R1、R2（分压） | `VIN` → R1 → **`MID`** → R2 → `GND`；`MID` 用网络端口跨页 |
| **P2** | U1 = **STM32F103C8T6**（48 脚，其余 NC） | `LED_PC13`(PC13) `PWM_OUT`(PA0) `ADC_IN`(PA1) `UART1_TX`(PA9) `UART1_RX`(PA10) `I2C1_SCL`(PB6) `I2C1_SDA`(PB7) `3V3`(VDD_1) `GND`(VSS_1) |

- 跨页网络：`MID` 在 P1 两个端口 + 网表合并后 R1.2 / R2.1 都是 `MID`（同一网络）。
- 引脚名是 EDA 原始写法（带后缀）：`PC13-TAMPER-RTC`、`PA0-WKUP`、`VSS_1`、`VDD_1` —— first-light 要能认出来。

## 怎么复现导出

```bash
# 客户端（已起桥）
lceda-pro open --path samples/two_page_f103/two-page-mcu.eprj3 --headless true
lceda-pro invoke --session <id> --code-file scripts/read-pins.js > pins.json
# 期望：52 行（P1 4 + P2 48），13 行 net 非空
```

## 实测记录（2026-12-20，客户端 4.1.128）

- `read-pins.js` 头两次跑遇到 3 个坑，都已修进脚本（见脚本顶部注释）：
  1. 刚 open 时 `getAllSchematicPagesInfo()` 先返回 `[]` → 轮询等图页出现；
  2. `openDocument` 后 `sch_PrimitiveComponent.getAll()` 会抛 `DOCUMENT_NOT_ACTIVE` → 重试；
  3. 4.1.128 引脚对象**没有 net 字段** → net 改从 `sch_Netlist.getNetlist()` 取，且**必须等图页打开之后**再调（否则返回空串）。
- 修好后：**一次调用 4.2 s → 52 行 / 13 个有网络 / P1+P2 都在**。
- first-light 解析：52 行 → `mcu_pins` 37 个 → `checks` 0 条 → `emit_gpio_init` 含 `GPIO_PIN_13`、`GPIO_PIN_0`、`GPIO_PIN_1`（见 `tests/test_multipage_real.py`）。
