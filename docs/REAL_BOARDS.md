# 真实开源板盲测（别人的工程）· 2026-12-25

> 目的：不看自家 `samples/`，拿 **GitHub 上别人的 `.eprj3` 工程** 走一遍完整管线
> （`lceda-pro open` → `read-pins.js` → 解析 → 识别 → 生成 → 编译）。
> 结果：**抓出 3 个真 bug，已修 + 加测试**（423 → 428 passed）。

## 板 1 · `ymm23596-gif/EDA-` · `projects/STM32F103C8T6`（STM32F103C8T6 最小系统板）

| 步 | 结果 |
|---|---|
| 取工程 | 5 个文件（`.eprj3` 2 KB + `PCB1.epcb2` + 2×`.esch2` + `.ecfg`），~2.4 MB |
| `lceda-pro open --headless true` | ✅ 拿到 sessionId |
| `invoke --code-file scripts/read-pins.js` | ✅ **163 行**引脚（位号/脚号/引脚名/坐标/网络名）|
| 解析 | **35 器件 / 163 脚 / 47 网络**；MCU = U1，**37 个端口脚** |
| 型号 | 网表没有 PARTTYPE → **「未识别」，按 STM32F103C8 生成**（报告里照实写）|
| 自动识别外设 | **USART1/2/3、I2C1、TIM1(CH1,CH4)、TIM2(CH1,CH2)、TIM3(CH1–4)、TIM4(CH3,CH4)、ADC1(2 通道)** → 20 个脚 claimed |
| 生成 + 编译 | `arm-none-eabi-gcc -Wall -Wextra` **0 告警**，`app.hex **180,360 B**` |
| 上板 | ❌ 没这块板（只到编译）|

**抓到 2 个真 bug（已修、已加测试）**
1. **`g_st_buf` 未定义 → 编译失败**（`Core/Src/main.c:379`）
   有 ADC 但 `selftest=False` 时，波形探针 `probe_dump_wave()` 仍引用 `g_st_buf`——而它只定义在 `selftest.c.in` 里（`selftest=True` 才生成）。
   修：`echo_body(..., has_wave=bool(selftest))`，无自测就退成 `WAVE:none` 桩（和「没有 ADC」同一条路）。
   测试：`tests/test_project.py::test_dump_wave_does_not_use_undeclared_buffer_without_selftest` / `..._when_selftest_on`。
2. **`validate_package` 误报 `PD0 / PD1：LQFP48 没有 D 端口`**
   STM32F103C8 的 LQFP48 **本来就有 PD0/PD1**（脚名 `PD0-OSC_IN` / `PD1-OSC_OUT`，晶振脚）。
   修：`PACKAGE_PORTS["STM32F103C8"]` 补 `"D": {0,1}`（roles 判为 OSC，不会配成 GPIO）。
   测试：`tests/test_mcu.py::test_validate_package_allows_osc_pins_on_lqfp48`。

**诚实写下的局限**：这块板的网络名全是 `PA0 / PA1 / …` 这种通用名 → 方向判不出 →
输出里照实写 **「未识别 143 个引脚（未生成初始化）」**，不硬猜。

## 板 2 · `Aye10032/github-history-3d` · `hardware/LED-Board`（纯 LED 板，无 MCU）

| 步 | 结果 |
|---|---|
| 解析 | 15 器件 / 32 脚 / 10 网络；**MCU 脚 = 0** |
| 行为 | `SystemExit: 没有识别到 MCU 引脚，无法生成工程` —— **优雅拒绝，不崩** |

## 前后对比
| 项 | 修前 | 修后 |
|---|---|---|
| `python -m pytest` | 423 | **426 passed** |
| 板 1 生成工程编译 | ❌ `g_st_buf` undeclared | ✅ 0 告警 · app.hex 180,360 B |
| 板 1 package 误报 | 2 条 | **0** |

## 复现
```bash
# 1) 下载工程（公开仓）→ 放到 <dir>/
# 2) 读引脚
lceda-pro open --path <dir>/STM32F103C8T6.eprj3 --headless true     # → sessionId
lceda-pro invoke --session <id> --code-file scripts/read-pins.js > pins.json
# 3) 解析（pins.json 是 {"ok":true,"value":[...]}，取 value 存成数组）
# 4) 生成 + 编译
python scripts/emit_project.py --pins pins_array.json --sdk <F103 CubeMX 工程> --out build/b1 --build
```


## 板 3 · `jzwsbdem/Balance-Car` · `PCB/STM32F407ZGT6`（STM32F407ZGT6 平衡车板）

| 步 | 结果 |
|---|---|
| 解析 | **76 器件 / 507 脚 / 141 网络**；MCU = U3，**109 个端口脚** |
| 型号 | 网表 PARTTYPE 全空 → `detect_target` = 未识别 → **兜底按 STM32F103C8** |
| 结果（修前）| **77 条封装问题**（`PD7 … PC12：LQFP48 未引出`）却**照样生成**了工程 —— 危险默认 |
| 修后 | `emit_project` 遇到 `package_problems > 0` **直接 SystemExit 拒绝**（除非 `allow_unsupported=True`）→ 已挡住：`封装配不上：77 条（例：PD7：…）` |

**bug 3（2026-12-26）**：兜底型号只是假设、不是识别。封装对不上还默默生成，等于把 F407 的 109 脚板当成 48 脚 F103 出代码。
修：`src/first_light/project.py` 加封装配不上就拒绝；测试 `tests/test_project.py::test_package_problems_block_generation`。

## 数字（当时 · 12-25）
| 项 | 修前 | 修后 |
|---|---|---|
| `python -m pytest` | 423 | **428 passed** |
| 板 1 编译 | ❌ `g_st_buf` | ✅ 0 告警 · 180,360 B |
| 板 1 封装误报 | 2 条 | 0 |
| 板 3 F407 | 默默生成 | **拒绝（77 条封装问题）** |


## 板 4 · `ymm23596-gif/EDA-` · `projects/STM32F103ZET6`（STM32F103ZET6 板，LQFP144）

| 步 | 结果 |
|---|---|
| 解析 | **49 器件 / 355 脚 / 124 网络**；MCU = U1，**112 个端口脚**（PE2… 有 E 口）|
| 型号 | PARTTYPE 空 → 未识别 → 兜底 F103C8 → **75 条封装问题**（例：`PE2：STM32F103C8 的封装里没有 E 端口`）|
| 修后行为 | **被拦住**：`SystemExit: 封装配不上：75 条…`（和板 3 同一条守卫）|
| 说明 | F1 家族 支持 的 只 有 **F103C8 的 LQFP48 引脚表**（+ F401CC）；ZET6 要 另补 引脚表 才能 生成 —— 这是 P2-2（更多 型号 ）的 缺口，不是 bug |


---

# 自己手上这块板：WeAct STM32F401CCU6（2026-12-26）

> 前 4 块是别人的开源工程（盲测）。这块是**真烧真跑**的第一块 F4 板。

| 步 | 结果 |
|---|---|
| SWD | ST-Link V2（FW V2J29S7）→ **Device ID 0x433 → STM32F401xD/E · 384 KB**（不是 xC/256 KB） |
| 生成 | USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1) ADC1(1 ch) ✅ |
| 编译 | `arm-none-eabi-gcc` **0 告警，181,318 字节** ✅ |
| 烧录 | `STM32_Programmer_CLI -w -v -rst` → `Download verified successfully` ✅ |
| 串口 | ❌ 0 字节（CH340 TXD↔RXD 短接回显正常；MCU 侧 CR1=0x202C、BRR=729、PA9 空闲高；PA10 读到 1 但发送时不抖 → 线到 PA10 没通）|
| 计分卡 | **3/9**（生成 ✅ 编译 ✅ 烧录 ✅）|

**抓到的真 bug**：F4 的 USART **RX 脚被配成 `GPIO_MODE_INPUT`**（F1 的写法）——
F4 必须 `GPIO_MODE_AF_PP` + `GPIO_AF7_USART1`，否则一个字节都收不到。
修：`project.py::_af_items(plan, family)`；测试 `test_f4_usart_rx_pin_is_alternate_not_input`。

**工具链坑**：老 `ST-LINK_CLI v3.0.0.0` 对 FW V2J29S7 报 "No ST-LINK detected"，且一跑就把探头打进坏状态
（要拔插 USB 才能恢复）→ `e2e.do_flash` / `reset_target` 只用 `STM32_Programmer_CLI`。

**环境笔记**：CH340 与 ST-Link 插同一个 USB 集线器时，CH340 一插 ST-Link 就掉；分开插即可。
