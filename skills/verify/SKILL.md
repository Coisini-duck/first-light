---
name: verify
description: Use when a first-light change is about to be called "done" — tests passing (430) is not the same as the firmware running. Walk the ladder L1 tests → L2 generate+compile (0 warnings) → L3 flash + boot (human confirms) → L4 on-board self-tests (9/9), and only claim the level you actually reached.
---

# verify · 「测试过了」≠「板子跑起来了」

改完生成器 / 引脚表 / 时钟 / 外设代码，准备说“好了”之前读这一篇。
它只管一件事：**你站在哪一级，就只能说哪一级的话。**

## 四级台阶

| 级 | 怎么证 | 能说 | 不能说 |
|---|---|---|---|
| **L1 单元** | `PYTHONPATH=src python -m pytest tests -q` → `430 passed` | “测试过了” | 不能说“能跑” |
| **L2 生成 + 编译** | 生成工程 → `arm-none-eabi-gcc -Wall -Wextra` **0 告警**，`.o` 非空 | “代码合法、类型正确” | 不能说“板子上行” |
| **L3 烧录 + 启动** | 人工确认 → 烧录（Verification OK）→ 上电**横幅**出现 | “硬件链路通” | 不能说“功能对” |
| **L4 功能实测（9/9）** | `python scripts/verify_all.py --port COMx`：生成 / 编译 / 烧录 / 横幅 / PWM·ADC / USART 回环 / 波形 / I2C 扫描 / 4096 B 压测 | **9/9 才能说“跑通”** | — |

## 步骤（按顺序，不跳）

1. **L1**：`PYTHONPATH=src python -m pytest tests -q`。不 430 就先查回归，别往下走。
2. **L2**：`python scripts/check_compile.py`（HAL 头文件要真），**0 告警是唯一可以说通过的条件**；有告警就原样贴出来。
3. **L3 前必须问人**（见 `AGENTS.md` §一）：烧哪个 hex、板子会怎么动、怎么断电；
   `y/N` 让用户自己答，不喂管道；一次只许一个程序占串口。
4. **L4**：`python scripts/verify_all.py --port COMx`。9 项逐条看，**失败的逐条贴原文**，不许只报总数。
5. **没有板子**（CI / 没串口 / 没 ST-Link）→ 只能到 L2 → 写“**未上板验证**”，
   不许把设计值冒充实测（`AGENTS.md` §三）。
6. 跑完把一条记录写进 `docs/REAL_BOARDS.md`，证据哈希按 `docs/evidence/SHA256SUMS` 重算。

## 这些**不算**通过

- 上次的读数不算：每一次都要**本次**的输出（带时间 / 端口 / 校验和）。
- “编译过了”“DRC 0 / 飞线 0”都不是这一层的证据 —— 这条线只认板上的读数。
- 部分通过就写部分通过：例 **F401 首次上板 3/9**（生成 ✅ 编译 0 告警 181,318 B ✅ 烧录 ✅ / 串口 0 字节）。
- 删 ISR / 加抑制注释 / 代码缩水 → `verdict=SUSPECT`、退出码 1（RC-07），不是 PASS。
- 没经人确认就调 `verify` / 模型基准 → 工具层直接拒（RC-10）。

## 一句话

**能说“过了”的只有两种：`430 passed` 和 `9/9`。** 中间每一级都要把话说到那一级的长度。
