# Changelog

## 未发布（2026-12-29）· 拒绝路径验收表 + 证据哈希清单（430 passed 不变）
- **`docs/BLOCKS.md`（外设积木）**：借同赛道「灵鹊·电路积木」的概念，把 first-light 的 4 个外设块（USART / TIM PWM / ADC / I2C）+ GPIO + 8 条 csrc 规则列成表（识别依据 / 默认参数 / 生成函数 / 钉子测试 / 踩过的坑），README 外设节加指针

- `docs/testcases.md` 新增「**八、拒绝路径 · 拦下来=通过**」12 条（RC-01…RC-12）：
  每条挂到已有 pytest 用例 —— 无 MCU 优雅降级 / CH32 硬拦截 / 其他 F4 型号拒绝 / 不支持型号有原因 /
  MULTI_BOARD 不猜 / 真实 F407·ZET6 封装对不上被拦 / SUSPECT 三种假修复 / 时钟不悄悄 clamp /
  缺 key 报变量名 / MCP verify·bench 需人工确认 / install_skill 不覆盖 / ESP-IDF flash 引脚 block
- **`examples/`**（对齐赛规「≥3 个可运行案例 + 预期结果」的交付形态）：`examples/README.md` + `case-01-f103-diag` / `case-02-fake-fix` / `case-03-regress`，每个含 `prompt.md`（任务原话）+ `README.md` + `expected_output.txt`（12-29 实跑快照）
- 修正 README 案例 3 的过时预期（样本 4 个 → **6 个**，实跑输出里 6 行）与 AGENTS.md 同处
- `scripts/make_evidence_sums.py`：16 个证据文件（`docs/*.json` 6 + `docs/verified/*.json` 8 + `report.html` + `evidence.html`）
  → `docs/evidence/SHA256SUMS`（LF，`sha256sum -c` 可核）；`--verify` 不一致退出码 1；`docs/evidence/README.md` 说明口径

## 未发布（2026-12-26 下午 · F401 第一次上真板）— 430 passed

- **真板：WeAct STM32F401CCU6 首次上电**（ST-Link V2 + CH340 + USB-C 供电）
  - ST-Link 读出的 **Device ID = 0x433 → STM32F401xD/E（384 KB Flash）**，不是 0x431/xC（256 KB）：WeAct 这块板报的是 D/E 家族
  - `verify_all --mcu STM32F401CC --port COMx`：**生成 ✅ · 编译 0 告警 181,318 B ✅ · 烧录 verify ✅ → 3/9**；
    串口（横幅/自测/回环/波形/I2C/压测）**未通过**——CH340 段接线在排查中（CH340 自身用 TXD↔RXD 短接过，回显正常）
- **抓真 bug（F4 代码生成）**：`_af_items` 里 USART 的 RX 脚对 F1/F4 一视同仁写 `GPIO_MODE_INPUT`——
  **F4 的 RX 必须配成 AF7 复用**（`GPIO_MODE_AF_PP` + `GPIO_AF7_USART1`），配成输入一个字节都收不到
  → 修 `src/first_light/project.py`（`_af_items(plan, family)`）；+1 测试
  `tests/test_f4_gen.py::test_f4_usart_rx_pin_is_alternate_not_input` → **430 passed**
- **工具链坑**：老 `ST-LINK Utility` 的 `ST-LINK_CLI v3.0.0.0`（对 ST-Link FW V2J29S7）报 "No ST-LINK detected"，
  且**一跑就把 ST-Link 探头打进坏状态**（随后 CubeProgrammer 报 `DEV_CONNECT_ERR`、`-l` 读出空 FW，必须拔插 USB 才恢复）
  → `scripts/e2e.py` 的 `do_flash` / `reset_target` **只用 `STM32_Programmer_CLI`**（`-c port=SWD -w <hex> -v -rst`）
- 环境笔记：**CH340 与 ST-Link 不要插同一个 USB 集线器**（Genesys GL850）—— 同 hub 时 CH340 一插 ST-Link 就掉

| 验证 | 本次结果 |
|---|---|
| `pytest -q` | **430 passed in 2.83s** |
| F401 生成/编译 | USART1 + I2C1 + TIM2 + ADC1 · **0 告警 181,318 B** |
| F401 烧录 | `Download verified successfully` ✅（STM32_Programmer_CLI）|
| F401 串口 | ❌ 0 字节（CH340 侧接线待查；固件侧 USART1 CR1=0x202C、BRR=729、PA9 空闲高）|

## 未发布（2026-12-26 · PyPI）— `pip install first-light-eda` 0.3.0 已上线

- **PyPI 已发布**：`first-light-eda` 0.3.0（https://pypi.org/project/first-light-eda/0.3.0/，wheel 151,589 B）
- 包名说明：`first-light` 上传被拒（**400: too similar to an existing project**——`firstlight` 已存在）→ 改名 `first-light-eda`；import 名仍是 `first_light`
- 验证：干净目录 `pip install --target ... first-light-eda==0.3.0` → `__version__ 0.3.0`、`codegen.detect` 跑通、`templates/selftest.c.in` 在包内 ✅

| 验证 | 本次结果 |
|---|---|
| PyPI JSON | name first-light-eda · version 0.3.0 · wheel 151,589 B |
| 干净安装 | import first_light 0.3.0 + plan USART1/I2C1/TIM2/ADC1 ✅ |

## 未发布（2026-12-26 · 多板 --ref / pins→配置对照页 / 第 4 块真板）— 429 passed

- **多板工程支持（--ref）**：≥2 个「像 MCU」的位号时不再猜（以前按票数最多自动挑）→ `SystemExit` 要求 `--ref U1`；`emit_project(..., mcu_ref="U1")` / CLI `--ref`；新 `pinmap.mcu_like_refs()`；+1 测试
- **`docs/pinmap.html`**：引脚 → 角色 → 初始化 的静态对照页（`scripts/gen_pinmap_page.py` 从真实 plan 生成）；展台首页加卡片
- **第 4 块真板盲测**：`ymm23596-gif/EDA-` 的 STM32F103ZET6 板（49 器件 / 355 脚 / 124 网络）→ 未识别 → 兜底 F103C8 → 75 条封装问题 → **被拦住**（正确行为；要生成得补 ZET6 引脚表 → P2-2）
- README 数字条：盲测 3 → 4 块；数字 428 → 429
- **P2-2 新家族（G0/GD32/CH32）本轮没做**（G0 要补 时钟树 + startup + HAL 模块 一整条，4–8 h）

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | **429 passed** |
| 多板 | 不给 --ref → 拒绝；`--ref U2` → 只生成 U2（4 脚）|

## 未发布（2026-12-26 · 外部 Agent 实调 + 分发门面）— 428 passed；版本 0.3.0

- **外部 Agent 实调**（`docs/AGENT_CALLS.md`）：Claude Code 2.1.291 经 `claude mcp add --scope project` 接 `scripts/mcp_server.py`（写入 `.mcp.json`），真调 `read_pins` / `check_design` 成功（9 pin；0 FAIL/0 RISK/1 UNKNOWN）
- **修**：Windows 管道首行 UTF-8 BOM → 第一条 JSON-RPC 解析失败 → `serve()` 加 `lstrip("\ufeff")`；+1 测试
- **修（第三块真板）**：`jzwsbdem/Balance-Car` STM32F407ZGT6（76 器件/507 脚/141 网络）无 PARTTYPE → 兜底 F103C8 → 77 条封装问题**照样生成** → 现在 `package_problems>0` 直接拒绝（`allow_unsupported` 可显式放行）；+1 测试；`docs/REAL_BOARDS.md` 加板 3
- **门面**：`pyproject.toml`（`first-light` 0.3.0，包名 PyPI 未被占）+ 已构建 `first_light-0.3.0-py3-none-any.whl`；**GitHub Pages 已开**（main /docs）→ `docs/index.html` 展台；`scripts/preflight_f401.py`（上板前一条命令自检）
- `__version__` 0.2.0 → **0.3.0**

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | **428 passed** |
| preflight | 关键项全 ✅（ST-LINK/Programmer/F4 SDK/WSL gcc/串口 COM3-6）|
| 外部 Agent | Claude Code 走 MCP：read_pins + check_design 成功 |

## 未发布（2026-12-25 · 盲测）— 别人的真板盲测：修 2 个 bug（g_st_buf / PD0-PD1），423 → 426 passed

- **真实开源板盲测**（`docs/REAL_BOARDS.md`）：GitHub 上 `ymm23596-gif/EDA-` 的 STM32F103C8T6 最小系统板（35 器件 / 163 脚 / 47 网络）走完整管线：官方 CLI 读引脚 → 识别 USART×3 / I2C1 / TIM1–4 / ADC1（20 脚 claimed）→ 生成 → gcc **0 告警**，`app.hex 180,360 B`；另 `Aye10032/github-history-3d` 的 LED 板（15 器件 / 32 脚，无 MCU）→ 优雅拒绝
- **修 bug 1**：有 ADC 但 `selftest=False` 时 `probe_dump_wave()` 引用未定义的 `g_st_buf` → 编译失败。改 `echo_body(..., has_wave=bool(selftest))`，无自测退成 `WAVE:none` 桩；+2 测试
- **修 bug 2**：`validate_package` 误报 `PD0/PD1：LQFP48 没有 D 端口`（LQFP48 有 PD0/PD1 = OSC_IN/OSC_OUT）。`PACKAGE_PORTS["STM32F103C8"]["D"]={0,1}`；+1 测试
- 同步把 README / JUDGES_GUIDE / testcases / REVIEW 的测试数字 423 → 426

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **426 passed** |
| 盲测板 1 | 生成 + 编译 ✅ 0 告警 · app.hex 180,360 B |
| 盲测板 2 | 无 MCU → 优雅拒绝 |

## 未发布（2026-12-25 · 文档）— README 顶部「一眼看数字」+「一条命令看结果」

- 借鉴同赛道作品「数字先行」：在 README 导航行下加一个 4 行数字条（全部可当场复现）：423 passed / 555 107 脚 · 多页 294 器件 717 脚 / 真机 9/9 计分卡 · UART 4096 B 零丢包 · 115200 baud 349 ms / 0 告警 · app.hex 158,437 B / 8 条纪律规则 · 8 个 MCP 工具 · 7 家 LLM T1 4/4 / 陷阱题 26 条：规则 26/26、模型 15–26/26
- 加一行「一条命令看结果」：`python scripts/demo_f103_diag.py`

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → 423 passed（3.5 s）|
| demo 命令 | `demo_f103_diag.py` → 末尾 `未识别 3 个引脚…：PC13, VSS, VDD`（与文档一致）|

## 未发布（2026-12-25 · 文档）— README：官方 CLI 数据入口提到最前 + 修 `--file` → `--code-file`

- README「这是什么」之后新增「**数据从哪来（官方 CLI）**」：`lceda-pro open --path <工程>.eprj3 --headless true` → `lceda-pro invoke --session <id> --code-file scripts/read-pins.js`；并写明「不自己解析 `.esch2` 几何、不用第三方解析库」
- 「30 秒看懂」首条新增 **数据从哪来（CLI）**：555 Blinky 读 107 脚 / 多页 294 器件 717 脚 → 评审 30 秒内看得到「赛制指定用 CLI 和 eprj3」的 CLI 这一环
- 修「用自己的工程」里过时的 `--file` → **`--code-file`**（本机 CLI 4.1.128 的 `--help` 里没有 `--file` 选项）
- 12-25 实测：headless `open` → `invoke --code-file read-pins.js` → 107 脚，与 `tests/fixtures/lceda_555_pins.json` 的 (ref,pin,name,net) 一致

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → 423 passed in 2.7 s |

## 未发布（2026-12-24 · 报告页）— 首屏加版本号 +「已通过 N/M 项」；未验证正面明写

> 借鉴同赛道 ProbePilot 的报告页写法（它首屏写「调试基线 · 已通过 1/8 项」+ 版本号 + 生成时间）。

- `docs/report.html`（`scripts/sweep.py` 的 `render()` 生成）：
  - sub 行加**版本号**：`生成时间 … · first-light v0.2.0 · STM32F103C8T6 蓝板 · …`
  - 判定徽章改成进度口径：`✓ 已通过 N/M 项（测试点在容差内）`
  - 页脚新增「**未验证（明写）**」：F401 真板 · ESP32 上板 · 多板工程 → 指向 `docs/testcases.md` 第六节
- `first_light.__version__`：`0.1.0-dev` → **`0.2.0`**（与 tag/release 对齐；`test_smoke` 的断言随之改 `0.2`）
- 新测试 `tests/test_report_render.py`（3 条）：版本号在 / 3/3 通过 / 超容差算 0/2 未过 / 未验证行在 → **423 passed**
- README「30 秒看懂」：边界后新增「**未验证（正面公示，不藏）**」一条；「看这里」Release 链接 v0.1.0 → **v0.2.0**；F4 状态更新为「F401 板 12-24 到货、未上板」

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **423 passed in 2.9 s** |
| 报告重渲染 | `python scripts/sweep.py --render-only` → 首屏 `first-light v0.2.0` + `已通过 7/7 项`；页脚「未验证（明写）」 |

## 未发布（2026-12-24）— MCP 只读工具 5 → 8（check_design / diff_revisions / lint_csrc）

- MCP Server 新增 3 个**只读**工具，都是已有能力的对外开口（不新造逻辑）：
  - `check_design(path, mcu?, roles?)` → 结构化 Finding 列表（code/level/state/target/message/evidence）+ 五态计数 + summary（`read_pins` 只给一行摘要，这个给可点的明细）
  - `diff_revisions(path_a, path_b)` → revdiff：moved/added/removed、DRIFT、`old_pins`（旧固件还写着的脚）+ summary
  - `lint_csrc(path, family?)` → 8 条源码纪律规则；传 `.c/.h` 或工程目录（自动跳过 Drivers/CMSIS/Middlewares/build/out/logs），返回 codes + findings
- `--selftest` 6 → **8 个调用**（+ `check_design`、+ `diff_revisions`），多打印一行结果
- 测试：`test_mcp_server.py` 5 工具 → 8 工具 + 6 个新用例（坏引脚报 NET_FUNC_MISMATCH / 无型号是 UNKNOWN 不是 PASS / DRIFT 6 条 moved + old_pins / 同一文件 PASS / ISR 非 volatile / 跳过 Drivers 目录）→ **420 passed**
- 计数统一 414 → **420**（README / AGENTS / REVIEW / DELIVERY_GATE / JUDGES_GUIDE / testcases；演示视频那一行注明「录制时 414 passed」）
- 动机：同赛道 OhmWatch 有 18 个 MCP 工具，我们只有 5 个 → 工具面偏薄

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **420 passed in 2.7 s** |
| MCP 自检 | `python scripts/mcp_server.py --selftest` → **8/8 通过**（含 check_design 0 FAIL/0 RISK/1 UNKNOWN、diff_revisions DRIFT moved 6）|

## v0.2.0 — 2026-12-23（把 v0.1.0 之后的 13 条「未发布」合并发布）

> v0.1.0（12-15）是 352 tests；这一版 **414 passed**。GitHub Release 附源码 zip + `SHA256SUMS.txt`。

**能力**（详见下方未发布条目）
- **F4（STM32F401CC）**：F4 向量表 → 代码生成适配 → `check_compile --mcu F4` → DMA 接收（Stream+Channel）/ 2 通道 ADC scan → `verify_all --mcu STM32F401CC`
- **G0 向量表** G0_G030_VECTORS（23 IRQ + 9 核异常，逐项照 `startup_stm32g030xx.s`）
- **ESP-IDF**：v5.5.7 真 `idf.py build` 跑通（build/esp32_real）
- **csrc 第 8 条** `UART_IRQ_NOT_ENABLED`（12-20 反应力测试器真事故）→ 8 条源码纪律规则
- **多页 `.eprj3` 实测**（read-pins.js 适配 4.1.128，52 行/13 跨页网络）+ **MULTI_BOARD** 明确报错（不假装支持）
- **改板回归** `revdiff`（逐网络 diff → DRIFT 退出码 1）
- 文档：计数统一 414 + README 首屏导航/定位句；演示视频重录 **375 → 414**

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **414 passed in 2.73 s** |
| 演示视频 | `first_light_demo.mp4` 重录（卡片数字 375 → 414；pytest 输出 6 行实跑格式）|
| release | `first-light-0.2.0.zip` + `SHA256SUMS.txt` 附在 GitHub Release |

## 未发布（2026-12-23）— 文档：计数统一 414 + README 首屏导航 / 定位句

- 过时的 **`411`** 计数统一改为 **414**（README / AGENTS / REVIEW / DELIVERY_GATE / JUDGES_GUIDE / testcases 共 19 处；CHANGELOG 历史条目不动）
- README 顶部新增导航锚点行（3 分钟导览 · 30 秒看懂 · 快速开始 · 验收表 · 交付门禁 · Skill · REVIEW）+ 定位句「**别人的 AI 停在画布上，我们的停在板子上**」
- 借鉴同赛道 Power-Budget（EDA 电源树扩展）的 README 首屏结构（定位句 + 锚点导航）；其 CHANGELOG 验证表格式我们已在用

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **414 passed in 2.90 s** |
| 文档一致性 | `grep -rn "\b411\b"` 只剩 CHANGELOG 历史条目（有意保留）|

## 未发布（2026-12-21）— G0 向量表（csrc 向量名核对支持 G030）

- **`G0_G030_VECTORS`**（23 个 IRQ + 9 个核异常）：数据源 `STM32CubeG0/Drivers/CMSIS/.../Templates/gcc/startup_stm32g030xx.s` 逐项抄入；`VECTOR_TABLES["g0"]` / `["g030"]` 由 `None` → 表
- G0 的合并向量照抄：`EXTI0_1_IRQHandler` / `EXTI2_3_IRQHandler` / `EXTI4_15_IRQHandler`、`DMA1_Channel2_3_IRQHandler`、`DMA1_Ch4_5_DMAMUX1_OVR_IRQHandler`、`TIM1_BRK_UP_TRG_COM_IRQHandler`；**没有** TIM2/TIM4、只有 USART1/2、I2C1/2、SPI1/2、ADC1
- 旧测试 `test_unknown_family_skips_vector_rule_without_false_positive` / `test_csrc_missing_vector_table_is_unknown` 用的 `family="g030"` 已不再是「无表家族」→ 改 `family="l0"`
- 新增 3 个测试（表内容 / F1 写法在 G0 上报 ISR_VECTOR_UNKNOWN / G0 已知 ISR 不报 VECTOR_TABLE_MISSING）→ **414 passed in 2.9 s**
- README：向量表说明与五态示例的 `--family g0` → `--family l0`；F4 对比表的 csrc 行补 G0

| 验证 | 本次结果 |
|---|---|
| 表格数据来源 | `startup_stm32g030xx.s`（ST CubeG0 官方）里 `grep -oE '[A-Za-z0-9_]+_IRQHandler'` 去重 = **23 个**，与 `G0_G030_VECTORS` 中的 IRQ 名一一对上 |
| 自动化测试 | `python -m pytest` → **414 passed in 2.93 s** |
| 规则回归 | bench_traps 26/26 · negative 3/3 · regress 6/6 · MCP 6/6 |


## 未发布（2026-12-20）— F4 收尾：DMA 接收 / check_compile / 2 通道 ADC / README F4 一节

- **F4 DMA 接收**：`dma_rx.c.in` 参数化（`{{DMA_CH}} {{DMA_CLK}} {{DMA_HT_FLAG}} {{DMA_TC_FLAG}} {{DMA_EXTRA}}`）；F4 用 `DMA2_Stream2 + DMA_CHANNEL_4`（USART1）、`DMA1_Stream5`（USART2），HT/TC 用 `__HAL_DMA_GET_HT_FLAG_INDEX(&g_hdma_rx)`
  - **顺手修了 DMA 模式原有的 3 条告警**（F1 也有）：`probe_dma_idle_handler` 缺前向声明、`probe_rx_start` unused（→ `__attribute__((unused))`）
- **`check_compile.py --mcu STM32F401CC`**：`FAMILIES` 表（cpu flags / 容量宏 / 头文件目录 / HAL 头）→ F4：`-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -DSTM32F401xC` + `STM32F4xx_HAL_Driver`
- **F4 2 通道 ADC（scan 模式）**：`ScanConvMode = ENABLE`、`NbrOfConversion = 2`、Rank 1/2 → 编译过
- **README 新增「F4（STM32F401CC / Black Pill）」一节**：F1↔F4 差异表 + 实测 text 尺寸
- 1 个新测试（F4 DMA stream/channel）→ **411 passed**

| 验证 | 本次结果 |
|---|---|
| F4 DMA 编译 | RC=0，text **65,548** / data 116 / bss 4,700；生成代码 0 告警（原 3 条已修）|
| F1 DMA 编译 | RC=0，text **64,264**；同样 0 告警 |
| check_compile F4 | ✅ 目标文件 1,016 B；F1 ✅ 968 B |
| F4 2 通道 ADC | ScanConvMode ENABLE / NbrOfConversion 2 / Rank 1,2 → RC=0，text **64,348** |
| 自动化测试 | `python -m pytest` → **411 passed** |


## 未发布（2026-12-20）— 六件收尾：F4 自测/verify_all F4 分支/ESP32 第二样例/MULTI_BOARD/脚本/文档

- **F4 的 ADC 初始化**（`codegen/peripherals.py` `_emit_adc_f4`）：F4 和 F1 不是一套 —— `ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4`（没 `RCC_PeriphCLKInitTypeDef` 那条路）、多填 `Resolution/EOCSelection/DMAContinuousRequests`、`Rank` 是数字、采样时间 `ADC_SAMPLETIME_56CYCLES`（F1 是 55CYCLES_5）、不调 `HAL_ADCEx_Calibration_Start` → **带 ADC 自测的 F4 工程编译通过**（text 64,316 / data 116 / bss 4,340）
- **`scripts/verify_all.py --mcu STM32F401CC`**：`PROFILES` 按家族切 SDK（F1→`E:/MCU/projects/F103_Diag`，F4→`E:/MCU/sdk/STM32CubeF4`）→ 生成 ✅ 编译 ✅（COM99 无板跳过；F1 默认路径不变 180,127 B / F4 181,318 B）
- **ESP-IDF 第二样例** `samples/esp32_blink` 也 `idf.py build` 过：`first_light.bin` **168,672 B**（0x292e0），app 分区余 84%
- **`scripts/esp_idf_build.sh`**：`bash scripts/esp_idf_build.sh build/esp32_blink` → export.sh + set-target esp32 + build（实测跑通）
- **`checks` 第 ④ 条 `MULTI_BOARD`**（多板工程不支持 → 主动报）：≥2 个位号各 ≥3 个端口脚，或同一位号同脚号却不同引脚名 → error + 处理建议。第一版「≥2 个位号有端口脚」把陷阱题 T05/T13/T21（I2C 从设备也用 PB6/PB7 命名）误报成多板 → 加 ≥3 门槛后 **bench_traps 回 26/26**
- **`docs/testcases.md` 未覆盖表刷新**：那条“未链接/未烧录”（已过时）改成「链接/烧录/真板进不了 CI」；多板行写明现在会报 `MULTI_BOARD`
- 测试：`tests/test_checks.py` +4（MULTI_BOARD×3 + 从设备不误报）、`tests/test_f4_gen.py` +1（F4 ADC 字段）→ **411 passed**

| 验证 | 本次结果 |
|---|---|
| F4 自测工程 | `emit_project(... roles={PA1:ADC1_IN1}, selftest=True, mcu=STM32F401CC)` → make **RC=0**，text 64,316 / data 116 / bss 4,340 |
| verify_all F4 | `verify_all.py --mcu STM32F401CC --port COM99` → 生成 ✅ 编译 ✅ 181,318 B（hex）；无板跳过上板项 |
| ESP32 blinky | `idf.py build` → Project build complete，first_light.bin 168,672 B（与 demo 同尺寸，两者最终配的 4 个脚相同）|
| 复现脚本 | `bash scripts/esp_idf_build.sh build/esp32_blink` → ✅（末尾打印产物路径）|
| 规则回归 | bench_traps **26/26** ｜ negative 3/3 ｜ regress 6/6 ｜ MCP 6/6 ｜ pytest **411 passed** |


## 未发布（2026-12-20）— F4 代码生成适配（STM32F401CC）

- **AF 号表** `src/first_light/mcu/f401cc_af.py`（自动生成：23 脚 / 46 条 AF，对齐 `f401cc.PIN_FUNCS` 0 缺 0 多）；脚本 `scripts/gen_af_f401_from_stm32duino.py`
  - 数据源：STM32duino `PeripheralPins.c`（文件头：由 CubeMX DB 6.0.180 生成）—— **CubeMX 的 `STM32F401C(B-C)Ux.xml` 只有信号名、没有 AF 号**（查过）
- **`project.py` 家族化**：`FAMILY_GEN`（hal_dir / hal_prefix / cmsis / startup / it / system / hal_modules）+ `COPY_FILES_FAMILY`；`emit_periph_gpio(plan, family)` → F4 写 `GPIO_InitStruct.Alternate = GPIO_AFx_<inst>`、不发 F1 的 `__HAL_RCC_AFIO_CLK_ENABLE()`
- **F4 时钟**：`emit_sysclock(mhz, "F4", hse=25)` → `templates/sysclock_f4.c.in`，`clock_f4.plan_f4(84, 25)` → **PLLM=25 PLLN=336 PLLP=4 PLLQ=7 → 84 MHz / USB 48 MHz**，FLASH_LATENCY_2，APB1 42
- **F4 SDK 骨架**（本地 `E:/MCU/sdk/STM32CubeF4`）：补 `Core/Startup/startup_stm32f401xc.s`、`Core/Inc/stm32f4xx_hal_conf.h`、`Core/Src/system_stm32f4xx.c`、syscalls/sysmem
- `csrc.report_tree`：跳过 `system_*.c` / `syscalls.c` / `sysmem.c`（F4 的 `system_stm32f4xx.c` 里有 `#if defined(DATA_IN_ExtSRAM)` 的 `GPIOD->` → 文本误报 CLK_NOT_ENABLED）；并修正「out_dir 在 build/ 下时文件全被过滤」的 bug（按相对路径判）
- 6 个新测试（`tests/test_f4_gen.py`）→ **411 passed**

| 验证 | 本次结果 |
|---|---|
| 生成 | `emit_project --pins samples/f103_diag/pins.json --sdk E:/MCU/sdk/STM32CubeF4 --mcu STM32F401CC` → 文件齐、missing=[]、csrc **0 条** |
| 编译 | WSL `arm-none-eabi-gcc 13.2.1 -mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -Wall -Wextra` → **MAKE_RC=0**；app.elf **text 58,288 / data 116 / bss 3,172**（hex f088）；生成代码 0 告警（HAL 自身 3 条 unused-parameter：stm32f4xx_hal_flash_ex.c）|
| AF 抽查 | PA9 USART1_TX→AF7 ｜ PA0 TIM2_CH1→AF1 ｜ PB6 I2C1_SCL→AF4 ｜ PA8 TIM1_CH1→AF1 |
| 时钟 | 84 MHz / APB1 42 / USB 48（PLLM 25·PLLN 336·PLLP 4·PLLQ 7）|
| 自动化测试 | `python -m pytest` → **411 passed in 2.26s** |
| 未做 | **上板**（没板）；`verify_all` 9 项未对 F4 跑过 |


## 未发布（2026-12-20）— F4 向量表（csrc 向量名核对支持 F4）

- `src/first_light/csrc.py`：新增 `F4_F401_VECTORS`（56 个 IRQ + 9 个核异常，逐项来自 ST `STM32CubeF4/Drivers/CMSIS/.../Templates/gcc/startup_stm32f401xc.s`）；`VECTOR_TABLES["f4"]/["f401"]` 从 `None` → 表
- F4 现在真核对中断函数名：写 F1 的 `TIM1_BRK_IRQHandler` 会报 `ISR_VECTOR_UNKNOWN`（F4 叫 `TIM1_BRK_TIM9_IRQHandler`）；`USART1_IRQHandler`/`OTG_FS_IRQHandler`/`DMA1_Stream0_IRQHandler`/`FPU_IRQHandler` 不报；`VECTOR_TABLE_MISSING` 不再出现在 f4
- 4 个新测试（`tests/test_csrc.py`）→ **411 passed**
- README：向量表说明改为「F1 与 F4 已有表；L0/G0 暂缺」

| 验证 | 本次结果 |
|---|---|
| 向量表条目 | 56 IRQ（F4 合并向量：TIM1_BRK_TIM9 / TIM1_UP_TIM10 / TIM1_TRG_COM_TIM11，DMA 是 Stream，ADC 单个 `ADC_IRQHandler`）|
| 负样本 | F1 写法 `TIM1_BRK_IRQHandler` 在 f4 → flagged ✓；`TIM2_IRQHandle` → flagged + 提示 `TIM2_IRQHandler` ✓ |
| 正样本 | `USART1_IRQHandler` in f4 → 不报、也不报 VECTOR_TABLE_MISSING ✓ |
| 自动化测试 | `python -m pytest` → **411 passed in 2.40s** |


## 未发布（2026-12-20）— ESP-IDF v5.5.7 真 `idf.py build` 跑通

- **WSL 装好 ESP-IDF v5.5.7**（`~/esp/esp-idf`）：release zip 272 MB 来自 `dl.espressif.cn` + `IDF_GITHUB_ASSETS=dl.espressif.cn/github_assets ./install.sh esp32` + 清华 pypi 装 python env；`pip install ninja`（IDF env）; `export.sh` 写进 `~/.profile`（`bash -lc` 生效 → `idf.py --version` = v5.5.7）
- `emit_esp_idf.py --pins samples/esp32_demo/pins.json --out build/esp32_real` → `idf.py set-target esp32` → `idf.py build` → **Project build complete**
  - `first_light.bin` **168,672 B**（`0x292e0`）；app 分区 1 MB 余 **84%**；bootloader / partition-table 齐
- 文档：README「第二个目标平台：ESP-IDF」验证表 ❌ → ✅；边界句 / REVIEW / JUDGES_GUIDE 同步；新增 `docs/esp_idf_build_20261220.md`
- 仍是 `samples/esp32_demo` 的 `GPIO6 (FLASH_CS)` 占 SPI flash 脚（生成器已标「无法启动」并跳过）→ **编译通过 ≠ 能跑**；上板实测仍未做（无 ESP32 板）

| 验证 | 本次结果 |
|---|---|
| idf.py build | ✅ Project build complete；first_light.bin 168,672 B；84% free |
| 版本 | ESP-IDF v5.5.7 / target esp32 / tools 860 MB（`/root/.espressif`）|
| 自动化测试 | 无变化（CI 里没有 IDF，这条是本地实测）|


## 未发布（2026-12-20）— csrc 第 8 条规则 UART_IRQ_NOT_ENABLED

- **新规则 `UART_IRQ_NOT_ENABLED`**（`src/first_light/csrc.py`）：调了 `HAL_UART_*_IT(&huartN)`（Receive_IT / Transmit_IT / ReceiveToIdle_IT），但整份工程里没有 `USART{N}_IRQHandler` 或 `HAL_NVIC_EnableIRQ(USART{N}_IRQn)` → FAIL。整份工程有任一条就不报（CubeMX 分别写 it.c / msp.c）；纯轮询 `HAL_UART_Receive` 不报；注释里提到函数名不算数
- **真机事故背书**：反应力测试器（12-20）串口发 `CMD:INFO` 一点回应都没有（只有 `BOOT:REACTION`），根因 **USART1 全局中断没开** —— `HAL_UART_Receive_IT` 挂上了，RXNE 中断进不来，回调永远不会被调
- **反事实验证**：现役 `main.c` 去掉 NVIC 两行 + `USART1_IRQHandler` → 报 `UART_IRQ_NOT_ENABLED`；原版整工程（main.c + it.c + msp.c）→ **0 FAIL**
- **5 个新测试**（`tests/test_csrc.py`）→ **411 passed**
- README / REVIEW / JUDGES_GUIDE / DELIVERY_GATE / verify_fix：7 条 → **8 条**，两条「真事故」都写进第一屏

| 验证 | 本次结果 |
|---|---|
| 反事实 | 去掉 NVIC+ISR 的 `main.c` → `UART_IRQ_NOT_ENABLED`（+ 单文件 CLK）；原版 4 文件 → **0 FAIL / 1 RISK（gpio.c 不存在）** |
| 自动化测试 | `python -m pytest` → **411 passed in 2.41s** |
| 不误报 | 有 `USART1_IRQHandler` ✓ 有 `HAL_NVIC_EnableIRQ`（另一文件）✓ 纯轮询 ✓ huart1 有、huart2 没 → 只报 USART2 ✓ |
| CI | GitHub Actions `CI` → **success**（`40a8fce`，12-20；bench_traps 26/26 · negative 3/3 · regress 6/6 · MCP 6/6）|


## 未发布（2026-12-20）— 真实多页 .eprj3 实测（read-pins.js 三坑）

- **新样例 `samples/two_page_f103/`**（真 `.eprj3` + `design.json` + `pins.json` + README）：P1 R1/R2 分压（`MID` 跨页端口）；P2 `U1` STM32F103C8T6（48 脚 / 13 有网络 / 其余 NC）
- **`scripts/read-pins.js` 修 3 个真坑**（客户端 4.1.128 实测）：
  ① 刚 open 时 `getAllSchematicPagesInfo()` 先返回 `[]`（文档还在加载）→ 轮询等图页；
  ② `openDocument` 后 `getAll()` 抛 `DOCUMENT_NOT_ACTIVE` / 返回空 → 重试 + 轮询；
  ③ 4.1.128 引脚对象**没有 net 字段** → 网表 `sch_Netlist.getNetlist()` 补 net，且**要等图页打开之后再调**（一上来调返回空串）
- **新测试 `tests/test_multipage_real.py`** 4 项 → **411 passed**
- `docs/testcases.md`：多页行改为「真实两页已验」；多板（位号重名）仍不支持

| 验证 | 本次结果 |
|---|---|
| 实时导出 | `lceda-pro open --headless` → `invoke --code-file scripts/read-pins.js` → **52 行 / 13 有网络 / P1+P2**（4.2 s，一次调用，新起客户端）|
| 解析 | 52 行全进；`mcu_pins` 37（48 脚减电源/晶振/NRST/BOOT0）；`MID` 跨页 2 行；`checks` 0 条 |
| codegen | `emit_gpio_init` 含 `GPIO_PIN_13`（PC13-TAMPER-RTC）/`GPIO_PIN_0`（PA0-WKUP）/`GPIO_PIN_1`/`GPIO_PIN_9`/`GPIO_PIN_6` |
| 自动化测试 | `python -m pytest` → **411 passed in 2.28s** |
| CI | GitHub Actions `CI` → **success**（`2b2a812`，12-20；首推 `0cdebe4` 因 regress 把 design.json 当引脚表失败 → regress 跳过 design*.json）|
| 边界 | 多板工程（一位号重名两板）仍不支持 |


## 未发布（2026-12-20）— 改板回归 revdiff

- **新增 `src/first_light/revdiff.py` + `scripts/diff_revisions.py`**：两版引脚表逐网络 Diff（`moved / added / removed`）；`moved` 或 `removed` → **DRIFT**，退出码 1 可进 CI；`old_pins()` 列「**旧固件还写着的脚**」；`--roles … --out` 按 rev B 重新生成初始化
- **新样例 `samples/f103_diag_revb/`**（改板后）：LED PC13→PB13、PWM PA0→PA8(TIM1_CH1)、USART1→USART2(PA2/PA3)、I2C1→I2C2(PB10/PB11) → 6 个网络换脚
- **11 个新测试**（`tests/test_revdiff.py`）→ **386 passed**
- README：`30 秒看懂` 加「改板回归」；`verify_fix` 之后加 `revdiff` 一节；首屏加一句「和『引脚契约』类工具的区别 —— **它出引脚宏，我们出能烧的完整初始化**」
- `docs/revdiff.md`（新）：判据四类 / 样例输出 / 边界 / 回归

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **386 passed in 2.10s**（离线，不需要 EDA 客户端 / API Key）|
| revdiff 样例 | `samples/f103_diag` → `f103_diag_revb`：**6 moved / 0 added / 0 removed**，退出码 1 |
| rev B 重生成 | `out/revb_init.c` 5,079 B：USART2 / I2C2 / TIM1 / ADC1，无重复函数 |
| CI | GitHub Actions `CI` → **success**（`9559fc6`，2026-12-20）|
| 上板复验（12-20）| `verify_all.py --port COM7` → **计分卡 9/9**，退出码 0（PWM/ADC 999Hz/51%，误差 0.10% / 1 点；波形 512 点；I2C 112；4096B 溢出 0；Checksum 0x0061CE56）|
| 边界 | 按网络比（非脚号）；N.C. 不比；不解析 .eprj3 本身（输入是 pins.json）|


## 未发布（2026-12-16）

- **F401CC 引脚表**（由 STM32CubeMX 6.18.1 MCU db 自动生成，`scripts/gen_pinmap_from_cubemx.py` → `mcu/f401cc.py`）：名实核对/封装校验对 F401 生效（不再 PIN_DATA_MISSING）；`tests/test_states.py` 的缺表用例改用 F401RE。+7 测试
- **多页原理图实测**：`load_pins_json` 对同一 (位号,引脚,引脚名,网络) 的重复行去重（`tests/fixtures/multipage_pins.json` + 4 测试）；真冲突不去重
- **假修复演示** `scripts/demo_fake_fix.py`（五档：PASS/SUSPECT/SUSPECT/NEW/REMAINING）+ 1 测试
- 375 passed

- **`verify_fix`（修复前后语义 Diff）**：`scripts/verify_fix.py --before <旧> --after <新>` 对两棵源码树各跑一遍 csrc，按 (规则码, 目标) 给 `resolved / remaining / new`；专抓三种假修复（删函数 / 删文件或代码骤减 / 新增抑制注释）→ `PASS / REMAINING / NEW / SUSPECT`，退出码仅 PASS 为 0。**告警归零 ≠ 修好了**。+7 测试 → **363 passed**
- **`docs/JUDGES_GUIDE.md`**：3 分钟评委导览（30 秒看懂 / 三条离线命令 + 预期输出 / 结果对照 / 7 规则 / 真机证据 / 边界），README 与 REVIEW 首屏已挂链接
- README：补「通道如实披露」（7 家均为官方 base_url 直连，无代理）

## 未发布（2026-12-20）— 验证表

> 自 2026-12-20 起：**每个版本下面必须带这张表**（数字都要能当场复现）。
> 写法参考 EasyEdaTool（cc38324/PcbCliTool）的 CHANGELOG——每个版本附多平台测试数 + Demo 结果。

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → **375 passed in 1.50s**（离线，不需要 EDA 客户端 / API Key）|
| CI | GitHub Actions `CI` → **success**（`9540d1a`，2026-12-18）|
| 编译 | `arm-none-eabi-gcc 13.2.1 -Wall -Wextra` → **0 告警** |
| 真机 | 生成代码替换手写固件 **5/5 通过**（`docs/验收_生成代码上岗_20261208.md`）|
| 多模型 | 7 家厂商 T1（4 脚判模式）**4/4**（`docs/verified/*.json`）|
| 假修复演示 | `scripts/demo_fake_fix.py` 五档全出（PASS / SUSPECT×2 / NEW / REMAINING）|

## 未发布（main）

- **csrc 第 7 条规则 `CLK_NOT_ENABLED`**：用了外设但整份工程没有 `__HAL_RCC_x_CLK_ENABLE()` → FAIL（真机闭环第一次烧录失败就是缺 `__HAL_RCC_TIM2_CLK_ENABLE`）；整份工程里有 enable 就不报（CubeMX 写在 msp.c 也算）。+4 测试 → 356 passed

## 0.1.0 — 2026-12-15

首个公开版本：从网表/引脚表到固件到上板诊断的闭环。

- **读**：`samples/` 里有 EDA 工程、`.net`、`pins.js` 等样例；`scripts/read-pins.js` 从 EDA 侧导出
- **判**：引脚占用 / 复用冲突 / 时钟 / 容量检查（`first_light.checks`, `clock`, `mcu`）
- **生**：`scripts/emit_project.py` 生成 STM32 HAL 工程并编译，0 告警
- **查**：`scripts/lint_csrc.py` / `first_light.csrc.py` 7 条源码纪律，输出 FAIL / RISK / UNKNOWN
- **测**：`scripts/verify_all.py`（上板 9 项计分卡 + `confirm_board=true`）+ `diagnose.py` 归因
- **接 AI**：`scripts/mcp_server.py`（零依赖手写 JSON-RPC）、`skills/`、`agent/`
- 测试：`python -m pytest` → 356 passed（无需联网、无需 EDA 客户端）
