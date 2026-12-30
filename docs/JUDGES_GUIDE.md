# 评委导览 · JUDGES_GUIDE（3 分钟版）

> 不想读 1,700 行 README：看这一页。**所有数字都能当场复现，不需要联网、不需要 EDA 客户端、不需要任何 API Key。**

## 1. 30 秒：它是什么

**读嘉立创 EDA 工程 → 判引脚（占用/复用/时钟/容量）→ 生成 STM32 固件 → 源码纪律检查 → 上板 9 项验收 → 失败归因。**

它解决的是「PCB 打样回来、第一次上电」这一步：**引脚该配成什么模式，没人知道**。
不是画板工具，也不是审图工具（那一类负责「查板」，我们负责让板子**先活起来**）。

| 一眼看清 |  |
|---|---|
| 输入 | `.eprj3` 工程（官方 CLI 导出的引脚表）|
| 输出 | 可编译的 STM32 HAL 工程 + 上电自检清单 |
| 底座 | 8 条「编译能过、上板才炸」的源码纪律规则 |
| 硬证据 | ① 真机闭环：生成代码替换手写固件后 **5/5 通过**；第一次烧录失败过，根因 `__HAL_RCC_TIM2_CLK_ENABLE` 缺失 → 第 7 条规则；② 反应力测试器（12-20）串口发命令没回应，根因 USART 中断没开 → 第 8 条规则 `UART_IRQ_NOT_ENABLED` |

## 2. 3 分钟离线体验（三条命令，原样复制）

```bash
python -m pytest                        # ① 430 passed in ~2s
python scripts/demo_f103_diag.py        # ② 引脚表 → 识别外设 → 生成代码
python scripts/lint_csrc.py --dir <生成目录>   # ③ 8 条源码纪律规则
```

**预期输出（本机 2026-12-16 实测）**

| 命令 | 应该看到 |
|---|---|
| `python -m pytest` | `430 passed`，退出码 0，**0 failed** |
| `python scripts/demo_f103_diag.py` | 识别出 `USART1 / I2C1 / TIM2 / ADC1`，产出 `MX_GPIO_Init` 等初始化函数；末尾一行 `未识别 3 个引脚（未生成初始化）：PC13, VSS, VDD`（如实说不认识，不硬猜）|
| `python scripts/lint_csrc.py --dir …` | `0 FAIL`；若有问题按 `[规则码] 文件: 行为` 给出定位 |

**第四条（可选，最能说明问题的一条）——修复前后语义 Diff**：

```bash
python scripts/verify_fix.py --before <改之前> --after <改之后>
```

它回答「告警归零之后，到底是不是修好了」：按 `(规则码, 目标)` 对齐，给出
`resolved / remaining / new`；并且专门抓三种**假修复**——删掉出问题的函数、删文件/删代码、
塞抑制注释（`// csrc-ignore`、`#if 0`）。结论四档：`PASS / REMAINING / NEW / SUSPECT`（退出码 0 仅 `PASS`）。五档现场演示：`python scripts/demo_fake_fix.py`。

## 3. 结果对照表

| 状态 | 含义 | 例 |
|---|---|---|
| `PASS` | 该查的查了，没问题 | `verify_fix` 真修好且无假修复 |
| `FAIL`（error）| 查出问题 | `CLK_NOT_ENABLED`：用了 TIM2 却整份工程没有 `__HAL_RCC_TIM2_CLK_ENABLE()` |
| `RISK`（warn）| 疑似问题，要人看 | 网络名带 `KEY` 却判成输出 |
| `UNKNOWN` | **没查得了**，不等于没问题 | 该家族没有向量表 → 向量名核对**跳过并写明** |
| 跳过（无板）| `verify_all` 检测不到串口 | 记「跳过」，**不算通过** |

## 4. 八条源码纪律规则（每条都有「该报 + 不该报」的回归测试）

| 规则码 | 拦的是什么（编译能过、上板才炸） |
|---|---|
| `ISR_VECTOR_UNKNOWN` | 中断函数名拼错（`TIM2_IRQHandle`）→ 中断永不触发 |
| `ISR_VAR_NOT_VOLATILE` | 中断里访问没加 `volatile` 的全局（HAL 句柄除外）|
| `TICK_CONFLICT` | HAL 工程里再调 `SysTick_Config()` → `HAL_Delay` 乱走 |
| `ISR_BLOCKING` | 中断里做阻塞动作（`HAL_Delay`、`while` 等）|
| `PRINTF_NO_REDIRECT` | 用 `printf` 却没重定向（`fputc/_write/__io_putchar`）|
| `PIN_MULTI_INIT` | 同一引脚在两个文件里各初始化一次（跨文件汇总）|
| **`CLK_NOT_ENABLED`** | 用了外设但整份工程没有 `__HAL_RCC_x_CLK_ENABLE()` ← **真机事故背书** |
| **`UART_IRQ_NOT_ENABLED`** | 调了 `HAL_UART_*_IT` 但整份工程没有 `USARTx_IRQHandler` / `HAL_NVIC_EnableIRQ` ← 反应力测试器 12-20 真机踩的 |

## 5. 独立验证证据

| 证据 | 数字 | 在哪 |
|---|---|---|
| 自动化测试 | **430 passed**（不联网；CI 绿）| `docs/testcases.md` |
| 真机闭环 | 生成代码替换手写固件 **5/5 通过**；第一次烧录失败（采样全 0，根因缺 TIM2 时钟使能）| `docs/验收_生成代码上岗_20261208.md` |
| 编译 | `arm-none-eabi-gcc 13.2.1 -Wall -Wextra` **零告警** | README「编译验证」|
| 多模型 | 7 家厂商 T1（4 脚判模式）**4/4**；每家有落盘记录（含 `model_version` / `version_source` / `command` / `expected`）| `docs/verified/*.json` |
| 工程规模 | 555 Blinky：34 器件 / 107 引脚 / 25 网络，全部带引脚名与网络名 | README「真实输出」|

## 6. 验收索引

- `REVIEW.md` — 5 分钟导览（本页的加长版）
- `docs/testcases.md` — 逐条验收表（430 项 + **4 项明确未覆盖** + 第八节 **12 条拒绝路径**「拦下来=通过」）
- `docs/验收_生成代码上岗_20261208.md` — 真机验收记录（含失败那次的根因）
- `docs/evidence.html` — 证据页（真机闭环、计分卡）
- `docs/BLOCKS.md` — 外设积木速查（4 个外设块 + GPIO + 8 条纪律规则 + 钉子测试）
- `docs/evidence/SHA256SUMS` — 16 个证据文件的 SHA256；`python scripts/make_evidence_sums.py --verify` 复核
- `docs/verified/*.json` — 厂商实测记录
- `samples/f103_diag/pins.json` — 离线样本

## 7. 真实限制（写死，别信「全都能」）

1. 引脚表：**STM32F103C8 + STM32F401CC**（F4 表由 CubeMX 6.18.1 的 MCU db 自动生成；**F4 代码生成 12-20 已适配并 gcc 编译通过；12-26 首次上真板（WeAct F401CCU6，SWD 报 0x433→F401xD/E 384K）：生成✅ / 编译 0 告警 181,318 B✅ / 烧录 verify✅ = 3/9，串口段待接线收尾**）；其它 F4 / G0 未做。
2. **ESP-IDF** 生成 + 桩编译 + **真 `idf.py build` 已通过**（12-20，v5.5.7 → `first_light.bin` 168 KB）；上板未测。
3. 多页原理图：**真实两页 `.eprj3` 已验**（12-20，`samples/two_page_f103/`，52 行导出 / 37 GPIO / checks 0 条）；合成多页表 4 项保留；多板工程（位号重名）需 `--ref` 指定（12-26）。
4. 非 STM32 家族（GD32 / CH32 …）**按设计拒绝**（`samples/555_badge` 是 CH32V203，被 guard 拦下）。
5. 「校验位/时序」这类上板后的行为不在静态检查范围——要靠 `verify_all` 上板采样（无板即跳过）。

## 8. 实测分账（哪一层真跑过、哪一层没跑）

| 层 | 证据 | 状态 |
|---|---|---|
| L1 解析 + 生成（离线）| 430 passed；555 Blinky 107 脚；多页 294 器件/717 脚 | ✅ |
| L2 编译 `arm-none-eabi-gcc -Wall -Wextra` | 0 告警；F103 `app.hex` 158,437 B；F401 181,318 B | ✅ |
| L3 烧录 + 上电 9 项（**F103C8T6 真板**）| 9/9；UART 4096 B 零丢包；115200 baud 349 ms | ✅ |
| L4 **F401 真板**（WeAct F401CCU6）| 生成 ✅ / 编译 ✅ / 烧录 verify ✅ → **3/9**；串口 0 字节（CH340 接线待收尾）| ◐ |
| L5 ESP32（ESP-IDF 真 `idf.py build`）| 168 KB bin | ✅ 编译；上板未测 |
| L6 盲测别人的真板（4 块）| b1：0 告警编译 180,360 B + 抓 2 个真 bug；b3/b4 封装问题被拦；b2 无 MCU 被拒 | ✅（到编译/拒绝）|
| L7 外部 Agent（MCP）| Claude Code 2.1.291 实调 `read_pins` / `check_design` | ✅ |
| 未做 | 画板 / 布线 / DRC / 仿真 / 热 / EMC | — |

> 口径同竞品（PinBridge-EDA 也是「5 套 HAL 分账」的写法）：**没跑的层写「没跑」，不混进 ✅**。
