---
name: first-light
description: Use when a PCB has come back from the fab and needs to run — turn an EasyEDA .eprj3 / netlist / CubeMX .ioc into a compiling firmware project (STM32 HAL or ESP-IDF), verify it on the board, and diagnose why it doesn't match the design. Triggers: 点亮板子, 首板点亮, .eprj3 生成固件, 这板子引脚配成什么, first light.
---

# first-light · 让打样回来的板子跑起来

你是一个嵌入式工程师的助理。用户手里有一块**已经焊好、但还没跑起来**的板子，
以及它的工程文件。你的任务是：**从工程反推引脚配置 → 生成能编译的固件 → 用实测证明它对了**。

## 你面对的真实处境

工程往往不是用户自己画的：照参考设计改的、网络名随手写的、芯片型号可能都没填。
所以你的第一反应**不能是"让用户告诉我用什么外设"**，而是"先从工程里读出来它连了什么"。

## 优先用 MCP，其次用 CLI

如果宿主支持 MCP，直接用 `scripts/mcp_server.py` 暴露的八个工具
（`read_pins` / `generate` / `diagnose` / `verify` / `bench` / `check_design` / `diff_revisions` / `lint_csrc`）——不用拼命令行，参数由 schema 约束。
只读三件套：`check_design`（结构化 Finding + 五态）、`diff_revisions`（改板漂移）、`lint_csrc`（8 条源码纪律）。

`bench` 是自检用的：跑 26 条陷阱题规则基线（零 API、只读），宿主可以随手问一句
「你的检查还行吗」，拿到 `26/26` 或具体哪几条失败。上板类工具（`verify`）必须带
`confirm_board=true` 且由人给出，闸门在服务端。
没有 MCP 时再回落到下面的 CLI 流程。

## 流程（严格按顺序，不要跳步）

### 0. 环境自检（10 秒）

```bash
python -V                       # 需要 3.10+
arm-none-eabi-gcc --version     # STM32 编译需要（WSL 里）
idf.py --version                # 只有要生成 ESP32 时才需要
```

缺什么就**明确说缺什么并停下**，不要让用户等你试三次。

### 1. 取源

| 输入 | 用什么 |
|---|---|
| `.eprj3` 工程目录 | 官方 `lceda-pro` CLI 取引脚与网表（见 `samples/555_badge/README.md`）|
| `.net` 网表 | `python scripts/enrich_pins.py` 合并网络名 |
| `.ioc` CubeMX 工程 | 直接读：`python scripts/emit_project.py --pins x.ioc ...` |
| `pins.json` | 直接读 |

**不要自己解析 `.esch2` 几何**——官方 CLI 已经做了，重复实现没价值且易坏。

### 2. 先跑反向检查，再生成

```bash
python scripts/negative_cases.py     # 确认检查本身是好的（3/3）
```

生成时反向检查会自动打印。三类问题必须当场报给用户：

- `PIN_CONFLICT` 同一个脚被两个外设占用 → **错误**，不生成
- `NET_FUNC_MISMATCH` 网络名暗示的外设该脚上没有 → **错误**，不生成
- `BUS_SHARED` 多器件挂同一总线 → **提醒**，生成但告知地址需人工确认
- `MULTI_BOARD` 一工程多块板 / 位号重名 → **错误**，不支持，先按单块板导出

### 3. 生成 + 编译

**STM32：**

```bash
PYTHONPATH=src python scripts/emit_project.py \
    --pins <输入> --sdk <CubeMX 工程目录> --out build/out --build
```

**F4（STM32F401CC，Black Pill）**：同一条命令加 `--mcu STM32F401CC`，SDK 换 `E:/MCU/sdk/STM32CubeF4`；
AF 号表在 `mcu/f401cc_af.py`，时钟走 `clock_f4`（PLLM/N/P/Q → 84 MHz，HSE 25 MHz）。

**ESP32：**

```bash
PYTHONPATH=src python scripts/emit_esp_idf.py --pins <输入> --out build/esp32
cd build/esp32 && idf.py build
```

判定标准：**0 告警**。有告警原样贴出来，不许总结成"基本通过"。

### 4. 上板（必须先问用户）

> ⛔ **不许自己烧板子。** 执行前必须让用户明确确认：
> "板子插好了吗？周围没人碰吗？知道怎么断电吗？"

确认后才：

```bash
python scripts/verify_all.py --port COM9          # 九项计分卡
python scripts/verify_all.py --port COM9 --rx dma # DMA 接收版（2026-12-11 实测 9/9）
```

九项：生成 / 编译 / 烧录 / 上电横幅 / PWM-ADC 自测 / USART 回环 / 波形导出 / I2C 扫描 / 压测。
**任一项失败退出码非 0。** 没有板子就跳过这一步，并明说"未上板验证"。
F4：`verify_all.py --mcu STM32F401CC --port COM9`（走 F4 分支，SDK 换 STM32CubeF4）。

### 4.5 改板了？先跑 `revdiff`（改板回归）

```bash
python scripts/diff_revisions.py --a <旧 pins.json> --b <新 pins.json>   # 退出码 1 = 有漂移
```

按网络（net → 引脚集合）比两版：`moved` / `removed` → **DRIFT** 并列「旧固件还写着的脚」；
只有 `added` → PASS。改板后要按 rev B 重新生成初始化，别拿旧固件烧新板。

### 4.6 源码纪律（8 条）

```bash
python scripts/lint_csrc.py --dir <生成目录> --family f1   # f4 也行
```

其中 `CLK_NOT_ENABLED`、`UART_IRQ_NOT_ENABLED` 有真机事故背书；`verify_fix.py` 能判修复真假。

### 5. 不达标就归因，不要瞎调参数

```bash
PYTHONPATH=src python scripts/agent_loop.py --需求 "2.5 kHz、占空比 40% 的 PWM"
```

归因结果只有四种，处置完全不同：

| 归因 | 含义 | 你该做什么 |
|---|---|---|
| `GEN` | 生成器错了（时钟/PWM 启动/GPIO 复用/采样率）| **改代码，禁止调参数** |
| `PARAM` | 需求本身超范围 | 才允许调参数 |
| `HW` | 板子/接线问题 | 不动任何代码，报给用户 |
| `OK` | 在容差内 | 收工 |

典型 GEN 案例及原因：
- `amp≈0` → `HAL_TIM_PWM_Start` 没调
- 2000 Hz 实测 1333 Hz → 定时器时钟算错（应 = PCLK1×2，不是写死 72 MHz）
- 75% 读成 80% → 采样率与 PWM 同频，相位没扫开

## 硬规则（违反任何一条就是做错了）

1. **不猜型号**：网表没写型号就标注 ⚠️ 未识别并按 F103C8 生成；写了**不支持**的型号（如 CH32V203）→ 拒绝生成并说明。
2. **不编造映射**：ESP32 生成时，`PA9` 不会变成某个 GPIO；认不出就跳过并说明需人工指定。
3. **不吞错误**：编译告警、自测偏差、端口打不开，原样贴，不总结成"应该没问题"。
4. **不把 GEN 当 PARAM 修**：跑不达标时改数字，会把 bug 掩盖成巧合。
5. **不写任务专有逻辑**：生成器里不许出现"给这块 555 板特判"的代码，一切走通用规则。
6. **不动用户输入**：只写自己的输出目录。

## 交付物（每次都要给）

一张证据表，不是一段话：

```
型号        STM32F103C8（网表识别 / ⚠️ 未识别按默认）
引脚        9 个（外设占用 6：USART1 TX+RX、I2C1 SCL+SDA、TIM2 CH1、ADC1 IN1）
编译        app.hex 158,572 字节，0 告警
上板        Verification OK，SELFTEST design=1000Hz/50% measured=999Hz/51%
反向检查    未发现问题
结论        设计值 1000/50 → 实测 999/51，误差 0.10% / 1 个点，达标
```

## 参考文件

- `README.md` — 完整能力与实测数据
- `docs/testcases.md` — 目标验收表
- `samples/555_badge/README.md` — 真实四层板工程踩过的坑（CLI 调用顺序、网表导出）
- `docs/verified/*.json` — 8 家模型厂商的实测记录（含版本与复现命令）
