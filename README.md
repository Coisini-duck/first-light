# 首板点亮 · First Light

[![CI](https://github.com/Coisini-duck/first-light/actions/workflows/ci.yml/badge.svg)](https://github.com/Coisini-duck/first-light/actions/workflows/ci.yml)

> 从嘉立创 EDA 工程到板子跑起来
> 参赛话题：`#嘉立创EDA AI生态热身赛`
> **评审先看**：[`docs/JUDGES_GUIDE.md`](docs/JUDGES_GUIDE.md)（**3 分钟版**：30 秒看懂 / 三条离线命令 / 结果对照 / 真机证据 / 边界）· [`REVIEW.md`](REVIEW.md)（5 分钟导览）

[3 分钟导览](docs/JUDGES_GUIDE.md) · [30 秒看懂](#30-秒看懂) · [快速开始](#快速开始) · [验收表](docs/testcases.md) · [可跑案例](examples/) · [外设积木](docs/BLOCKS.md) · [交付门禁](docs/DELIVERY_GATE.md) · [Skill](skills/first-light/SKILL.md) · [verify Skill](skills/verify/SKILL.md) · [REVIEW](REVIEW.md) · [在线展台](https://coisini-duck.github.io/first-light/)

> **一眼看数字**（全部可当场复现，不用联网、不用 EDA 客户端、不用 API Key）
> · **430 passed**（`python -m pytest`，~2 s，CI 绿）· 官方 CLI 读真工程：555 Blinky **107 脚**，多页 **294 器件 717 脚**
> · 真机：**上板 9/9 计分卡**、UART 4096 B **零丢包**、115200 baud 实测 349 ms · 生成工程 `arm-none-eabi-gcc -Wall -Wextra` **0 告警**（`app.hex` 158,437 B）
> · **8 条**「编译能过、上板才炸」源码纪律规则 · **8 个 MCP 工具** · **7 家 LLM** T1 4/4
> · 换问法就分层：同一张引脚表 24 条「该怎么配」7 家全对 → 26 条「哪里配错了」**规则 26/26、模型 15–26/26**（**模型擅长生成，不擅长否定**）
> · **真实开源板盲测 4 块**（别人的工程，`docs/REAL_BOARDS.md`）：F103C8 板 35 器件 163 脚 0 告警编译（180,360 B）· 无 MCU 板优雅拒绝 · F407 板 507 脚 / F103ZET6 板 355 脚 → **被拦下**（封装对不上）；**盲测抓出并修 3 个 bug**（423→428）
>
> **一条命令看结果**：`python scripts/demo_f103_diag.py` → 引脚表 → 认出 USART1 / I2C1 / TIM2 / ADC1 → 生成 `MX_GPIO_Init()` → 上电自检清单

---

## 这是什么

PCB 打样寄到了，板上电，灯不亮。

问题往往不在焊接，而在于——**没人知道这颗 MCU 的哪些引脚该配成什么模式**。

`first-light` 通过嘉立创 EDA 官方 CLI 读取 `.eprj3` 工程，还原出「器件 → 引脚 → 网络」的真实连接关系，
生成 MCU 的 GPIO 初始化配置和一份上电自检清单，让板子第一次上电时就能看见自己活着。

> **数据从哪来（官方 CLI）**
> ```bash
> lceda-pro open --path <工程>.eprj3 --headless true                 # → sessionId
> lceda-pro invoke --session <id> --code-file scripts/read-pins.js   # → 每脚一行：ref / pin / name / x / y / dir / net
> ```
> 只吃官方 CLI 的输出（`src/first_light/parser/cli_pins.py` 解析），**不自己解析 `.esch2` 几何、不用第三方解析库**。

它不是画板工具，不是审图工具，也不生成硬件描述语言。
它只解决一件事：**把已经做出来的板子，先跑起来。**

> **和「查板」类工具的区别（同赛道）**：那一类读原理图/PCB/Gerber，只读地找电气缺陷（**查板**）；
> first-light 从引脚表**生成可烧录固件**并真机上板验证（**造板**）。
> 一句话：**它查板，我们造板；它找错，我们让板子先活起来。**
>
> **和「引脚契约」类工具的区别（同切口）**：那一类从网表生成 `pins.h` / 查引脚脱钩（网表 ↔ 固件一致性）；first-light 把引脚表直接变成**能编译的外设初始化**（波特率 / PSC·ARR·CCR / ADC 采样），再往上做源码纪律、修复语义 Diff 与**上板 9 项计分卡**。一句话：**它出引脚宏，我们出能烧的完整初始化。**

> **和「EDA 里画板」类工具的区别**：另一类（如闭源的 EasyEdaTool / cc38324/PcbCliTool）做的是在 EDA 里生成工程、自动布线、铺铜、DRC、出 Gerber/BOM——管的是**画板**。first-light **不画板、不布线、不导生产文件**：它接在板子打样回来之后。一句话：**它们管画，我们管活。**

> **定位句**：别人的 AI 停在画布上，我们的停在板子上。

---

## 30 秒看懂

- **数据从哪来**：**嘉立创 EDA 官方 CLI** —— `lceda-pro invoke --session <id> --code-file scripts/read-pins.js`（脚本随仓库给）→ 每脚一行「位号/脚号/引脚名/坐标/网络名」；555 Blinky 读 107 脚、多页 294 器件 717 脚。**赛制「指定使用 CLI 和 eprj3」的 CLI 这一环就是它**
- **是什么**：读嘉立创 EDA 工程 → 判引脚（占用/复用/时钟/容量）→ 生成 STM32 HAL 工程（0 告警）→ 源码纪律检查 → 上板 9 项计分卡 → 失败归因（GEN/PARAM/HW）。给「打样回来、第一次上电」用。
- **一条命令**：`python -m pytest` → **430 passed**（不联网、不需 EDA 客户端；GitHub Actions 绿）
- **两条真事故**：① 真机闭环第一次烧录失败，根因是生成代码缺 `__HAL_RCC_TIM2_CLK_ENABLE` → csrc 第 7 条规则 `CLK_NOT_ENABLED`；② 反应力测试器串口发命令没回应，根因 `HAL_UART_Receive_IT` 挂了但 USART 中断没开 → 第 8 条规则 `UART_IRQ_NOT_ENABLED`
- **三个场景**：见下节「三个场景：直接复制给 AI 的一句话」（①上电前 ②生成后 ③上电后）
- **修复验收**：`python scripts/verify_fix.py --before <修前> --after <修后>` 对两棵树做语义 Diff（resolved / remaining / new），并抓三种假修复：删函数、删代码、加抑制注释——**告警归零 ≠ 修好了**
- **改板回归**：`python scripts/diff_revisions.py --a <旧 pins> --b <新 pins>` 逐网络 diff → 网络换脚/删网络判 **DRIFT**（退出码 1，可进 CI），并列出「旧固件还写着的脚」——改板后按 rev B 重新生成
- **多页原理图**：真实两页 `.eprj3` 已验（`samples/two_page_f103/`：P1 分压 + P2 STM32F103C8T6，52 行 / 13 个网络跨页合并；`scripts/read-pins.js` 适配客户端 4.1.128）
- **边界（诚实）**：引脚表 **F103C8 + F401CC**（F4 表由 CubeMX db 自动生成；**F4 生成已适配 12-20**：AF 号表 + F4 时钟 + F4 HAL，gcc 编译过（text 58,288 B），**12-26 首次上板：生成✅/编译 0 告警 181,318 B✅/烧录 verify✅ = 3/9，串口段待接线**）；ESP-IDF **真 `idf.py build` 已通过**（12-20，v5.5.7，first_light.bin 168 KB；上板未测）；非 STM32 按设计拒绝
- **未验证（正面公示，不藏）**：F401 真板串口段（已烧录 3/9，串口 0 字节待接线）· ESP32 上板未测 · 多板工程直接报 `MULTI_BOARD` 拒绝 · L0 无家族支持 · 4 项测试明确未覆盖（`docs/testcases.md` 第六节）——**报告页 `docs/report.html` 底部同样明写**
- **看这里**：[Release v0.2.0](https://github.com/Coisini-duck/first-light/releases/tag/v0.2.0) · [`docs/testcases.md`](docs/testcases.md)（430 项 + 4 项明确未覆盖）
- **交付门禁**：[`docs/DELIVERY_GATE.md`](docs/DELIVERY_GATE.md) —— 提交前必过：`pytest` 全绿 + CHANGELOG 带验证表 + `verify_fix` 真修复（**告警归零 ≠ 修好了**）

## 为什么不是 CubeMX

CubeMX 从「我要用哪些外设」开始——你得先知道自己要什么。
`first-light` 从「板子上已经连了什么」开始——它从既成事实反推配置。

对第一次打板的人来说，后者才是真实处境：工程是照参考设计改的，引脚是别人定的，网络名是随手写的。
而 CubeMX 需要的那些信息，恰恰是这批人手里没有的。

## 与官方 skill 的分工

嘉立创官方已开源 [`easyeda-eprj3-skill`](https://github.com/easyeda/easyeda-eprj3-skill)（MIT）
与 [`easyeda-viewer`](https://github.com/easyeda/easyeda-viewer)（Apache-2.0）。
**本项目不重复它们的工作，而是接在它们后面：**

| | 官方 eprj3-skill | first-light |
|---|---|---|
| 所处阶段 | **打样之前**：从电路定义生成工程 | **打样之后**：板子回来第一次上电 |
| 输入 | `design.json`（电路定义） | 已有 `.eprj3` 工程 |
| 产物 | 原理图 + PCB 布局布线的 `.eprj3` | `MX_GPIO_Init()` + 上电自检清单 |
| 回答的问题 | 「把它画出来」 | 「焊出来之后，它该配成什么」 |

中间隔着一周打样和一次焊接。**官方负责造板子，本项目负责让板子活着。**

本项目直接使用官方 CLI 作为数据源（`pins.js` / `eda.js netlist`），不自行解析 `.esch2` 几何。

## 技术路线

```
.eprj3 工程
  → 官方 CLI（pins.js --json）导出：位号 / 引脚号 / 引脚名 / 网络名
  → 筛选 MCU 上的端口引脚（按引脚名识别，不依赖器件型号）
  → 生成 MX_GPIO_Init() 等价配置
  → 输出上电自检清单
```

赛制要求「指定使用 CLI 和 eprj3」，本项目的输入层即构建于此。

### 为什么不自己解析原理图

`.esch2` 里**没有显式的网络记录**，连通性要靠 WIRE / PIN 的坐标几何推导，
一个像素的偏差就断网。官方 CLI 已经把这件事做完了，重复一遍只增加出错面。

## 实测数据（2026-12-06，真机）

环境：CLI `4.1.123.e61f456f`（门槛 4.1.94）／样本工程 `555 Blinky`

| 项 | `pins.js --json` | `eda.js netlist` |
|---|---|---|
| 器件 | 34 | 34 |
| 引脚 | 107 | 107 |
| 网络 | 25 | 25 |
| **引脚名（PA0/PC13）** | ✅ 107/107 全带 | ❌ **没有** |
| 器件型号 | ❌ 没有 | ✅ 有 |
| 未连接引脚 | 8 个，`net` 为 `None` | — |

**两条命令交叉验证**：与工程内 Protel `.net` 的解析结果一致（`U1.5 → BAT / BAT_P`、34 元件、25 网络）。

> 结论：做 GPIO 代码生成必须用 `pins.js`——只有它同时给「引脚号 + 引脚名 + 网络名」。

## 三个场景：直接复制给 AI 的一句话

> 把你的 AI（Claude Code / Codex / 任何能跑命令的 agent）接到这个仓库上，然后**复制下面那句**。三句对应板子的三个阶段；**上电前 / 上电后 / 不亮**。跟"审原理图、审 PCB"的工具互补：它们管图纸，这里管固件与上板。

| 场景 | 直接复制给 AI 的一句话 | 它会做什么 |
|---|---|---|
| **① 上电前 · 能不能上电** | 「用 first-light 读 `samples/f103_diag/pins.json`，**不要生成代码**，先给我一份"能不能上电"的判断：每个外设占了哪些脚、有没有复用冲突、时钟有没有配、这个型号的 Flash/RAM 够不够。」 | 调 `read_pins`，对照 MCU 家族引脚功能表，输出引脚占用 + 冲突 + 容量；**不确定的标 UNKNOWN，不编** |
| **② 生成 · 生成完先别烧** | 「用 first-light 从 `pins.json` 生成 STM32F103C8 工程到 `build/x` 并编译；生成后跑 `lint_csrc`，把 **FAIL / RISK / UNKNOWN** 三档逐条列出来，别只报一个"通过"。」 | `emit_project.py --build`（0 告警）→ 自动跑源码纪律检查（6 条：ISR 变量 volatile、向量名、SysTick 冲突、printf 重定向、复用引脚…），**五态输出** |
| **③ 上电后 · 不对就诊断** | 「板子插在 COM9：用 first-light 跑 `verify_all --port COM9`（**confirm_board=true**）；哪一项失败，就用 `diagnose` 把我给的指令值（1000 Hz / 50%）和实测（999 Hz / 51%）对比，告诉我这是取整误差，还是采样率不够。」 | 九项验收计分卡（含硬件回环自测）→ 归因：设计错 / 生成错 / 环境错；没插板子会明确说"跳过"，**不等于通过** |

**为什么这么问有用**：它不靠感觉——`read_pins` 的"不确定"、`lint_csrc` 的 `UNKNOWN`、`verify_all` 的"跳过"三处都**不假装绿灯**；
每句话都带一个可复核的产物（引脚占用表 / 告警数 / 计分卡）。

### 真实输出（2026-12-15 20:3x 在本机复跑，可直接对）

场景 ①（`python scripts/demo_f103_diag.py`，用的是 `samples/f103_diag/pins.json`）：

```
== 引脚表 ==
  PC13   pin 2   net=LED_PC13
  PA0    pin 10  net=PWM_OUT
  PA1    pin 11  net=ADC_IN
  PA9    pin 30  net=UART1_TX
  PA10   pin 31  net=UART1_RX
  VSS    pin 47  net=GND
  VDD    pin 48  net=3V3
  PB6    pin 42  net=I2C1_SCL
  PB7    pin 43  net=I2C1_SDA

== 识别结果 ==
   USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1) ADC1(1 通道)
   未识别： PC13, VSS, VDD

== 生成的代码 ==
/* 由 first-light 从网表自动生成 · 目标 STM32F103C8Tx */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
  __HAL_RCC_GPIOC_CLK_ENABLE();
  /* PC13 ← LED_PC13（网络名含输出特征（LED/EN/CS/MOSI…）） */
  GPIO_InitStruct.Pin = GPIO_PIN_13;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOC, &GPIO_InitStruct);
```

场景 ② 的底座（2026-12-24 复跑）：`python -m pytest` → **430 passed in 2.9s**（0 failed）。

> 数字会随提交变化；**以你屏幕上的输出为准**，重点是 0 failed。


---

## 快速开始

### 环境

```bash
git clone https://github.com/Coisini-duck/first-light.git
cd first-light
pip install -r requirements.txt
export PYTHONPATH=src        # Windows: set PYTHONPATH=src
```

> 也可以从 PyPI 装：`pip install first-light-eda`（import 名仍是 `first_light`）。
> 包名带 `-eda` 是因为 PyPI 上 `first-light` 与已有项目过于相似（被拒），不是笔误。

### 先跑测试（不需要 EDA 客户端，不联网）

```bash
python -m pytest                 # 430 passed（无需装包、无需 PYTHONPATH）
```

### 三个可运行案例（含预期结果）

> 固定输出快照 + 任务原话见 [`examples/`](examples/)（case-01 / case-02 / case-03，各含 `prompt.md` · `README.md` · `expected_output.txt`）。


评委复现只需这三条。前两条**不需要 EDA 客户端、不需要硬件、不联网**。

#### 案例 1 · 单元测试（约 1 秒）

```bash
export PYTHONPATH=src
python -m pytest tests -q
```

**预期结果**：`430 passed`，退出码 0。（数字随测试增加会变，以运行输出为准；重点是 **0 failed**。）
（测试里不发网络请求：厂商层用 monkeypatch 替掉 `urlopen`，只测协议拼接与错误处理。）

#### 案例 2 · 从 CubeMX 工程生成可编译固件（约 30 秒）

```bash
export PYTHONPATH=src
python scripts/emit_project.py \
    --pins samples/cubemx_demo/demo.ioc \
    --sdk <你的 CubeMX 工程目录> \
    --out build/demo --build
```

**预期结果**：生成 `build/demo/` 下完整工程并编译通过，
末行形如 `app.hex : 158,437 字节`，告警数 **0**。
六个引脚被识别为 `USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1)`。

#### 案例 3 · 全样本回归（约 40 秒）

```bash
export PYTHONPATH=src
python scripts/regress.py
```

**预期结果**（2026-12-29 实跑）：

```
拦 samples\555_badge\badge4.net                   未识别              guard   按设计拦截（型号不支持）
✅ samples\555_badge\pins.json                    STM32F103C8      emit    
✅ samples\cubemx_demo\demo.ioc                   STM32F103C8      emit    
✅ samples\f103_diag\pins.json                    STM32F103C8      emit    
✅ samples\f103_diag_revb\pins.json               STM32F103C8      emit    
✅ samples\two_page_f103\pins.json                STM32F103C8      emit    

样本 6 个：通过 6（其中按设计拦截 1），失败 0
```

第三条是**故意的**：`badge4.net` 是一块 CH32V203（RISC-V）的板子，
引脚名与 STM32F103 完全相同，按 STM32 生成会「编得过、烧不进」——所以被拦在生成之前。

#### 附加 · 一键九项验收（需要板子 + ST-Link）

```bash
python scripts/verify_all.py --port COM9
```

**预期结果**：九项全过、退出码 0，其中自测行形如
`SELFTEST design=1000Hz/50% measured=999Hz/51% amp=4090`。
没有硬件时跳过这条即可，前三条足以复现核心能力。

### 用自己的工程

需要嘉立创EDA专业版桌面客户端（4.1.70 及以上，CLI 已内置）。

```bash
# 1. 起桥（隐藏到托盘）
"E:\lceda-pro\lceda-pro.exe" --owner
lceda-pro doctor                         # 期望 connected: true
lceda-pro mode query

# 2. 从工程里读引脚（脚本随仓库提供：scripts/read-pins.js）
lceda-pro invoke --session <session-id> --code-file scripts/read-pins.js --args '{"refs":["U1","U2"]}' > pins.json

# 3. 生成 GPIO 初始化代码
python -c "
from first_light.parser import load_project
from first_light import pinmap, codegen
prj = load_project('pins.json')
print(codegen.emit_gpio_init(pinmap.mcu_pins(prj), mcu_name='STM32F103C8Tx'))
"
```

> ⚠️ **仓库里的 555 样本是纯模拟板，没有 MCU。**
> 对它的引脚表调 `mcu_pins()` 会返回空，`emit_gpio_init([])` 会输出一行说明性注释而不是编造代码。
> 这是刻意的降级行为，有专门测试守着（`test_555_has_no_mcu_and_codegen_degrades`）。
> 要看完整的「引脚→GPIO 代码」链路，看 `test_end_to_end_cli_json_to_gpio_code`：
> 它把真实引脚数据改造成一块 STM32 板，走完解析、判角色、生成、断言四步。

#### `pins.json` 的格式

`scripts/read-pins.js` 输出**每引脚一行**的扁平数组：

```json
[{"sheet":"Schematic1/P1","ref":"U1","pin":"5","name":"BAT",
  "x":386,"y":760,"dir":"right","net":"BAT_P"}]
```

`name`（PA0 / PC13 这类端口名）是生成 GPIO 代码的关键，**必须存在**。
`net` 是**尽力而为**：取不到就留空串，解析器按 NC 处理，**不会猜一个网络名**。

> 历史坑：脚本一度输出按器件分组的嵌套结构（`[{ref,pins:[...]}]`），
> 而解析器只认扁平结构，结果 README 快速开始**静默产出空工程**（无报错、无输出）。
> 现在 `load_pins_json()` 两种形态都吃（`_flatten_pins`），脚本只产扁平结构，
> 并有 4 个测试钉住这个契约。

**没有网络名的引脚不会被静默丢弃**：识别到的端口引脚会以注释形式列在生成代码末尾
（`未生成（N 个引脚无网络名…）`），让你知道是缺网络名，而不是脚本没读到。

### 外设初始化生成（串口 / 定时器 PWM / ADC）

> 外设「积木」速查：`docs/BLOCKS.md` —— 识别依据 / 默认参数 / 生成的函数 / 钉子测试 / 踩过的坑（含 8 条纪律规则）。

GPIO 之外，还能生成 USART、TIM PWM、ADC 的初始化代码。命令：

```bash
export PYTHONPATH=src
# 端到端：网表 → 可编译工程 → 烧录 → 自检

`codegen` 产出代码片段（粘进已有工程），`project` 产出**完整工程**（`make` 就是 hex）。
两者都要有：片段能嵌入，工程能证明链路真的通。

```bash
python scripts/e2e.py --pins samples/f103_diag/pins.json --sdk E:/MCU/projects/F103_Diag
# [1] 生成工程  [2] 编译  →  ✅ app.hex 147,068 字节，0 warning

python scripts/e2e.py ... --flash --verify      # 加这两步才会碰板子
```

实测（WSL arm-none-eabi-gcc 13.2.1，`-Wall -Wextra` **零告警**）：

| 项 | 结果 |
|---|---|
| text / data / bss | 48,804 / 12 / 1,796 |
| app.hex | 147,068 字节 |
| 编译告警 | **0** |

## 生成固件带自检横幅

有串口时，生成的 `main.c` 会自动把 `printf` 重定向到 USART1，上电打印：

```
[first-light] OK mcu=STM32F103C8 pins=9 periph=USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1,CH2)
```

这条横幅让脚本能自动判定"**真的在跑**"，而不是只证明"能编译"。

## 自己生成复用引脚配置（关键）

`emit_peripherals()` 只生成外设控制器本身，不碰 GPIO：PA9 要 `AF_PP`、
PB6/PB7 要 `AF_OD`、ADC 脚要 `ANALOG`。不配这些，**代码能编过但外设一个都不工作**。
所以工程生成器补了 `MX_Periph_GPIO_Init()`，并在 `MX_GPIO_Init` 里排除这些脚，
避免 AF 配置被覆盖。

## 源码纪律检查：编译能过、上板才炸的七类问题

引脚表对了，代码仍然可能出事。`src/first_light/csrc.py` 检查的是**代码层面**的八类问题：

| 规则 | 拦的是什么 | 为什么编译器不报 |
|---|---|---|
| `ISR_VECTOR_UNKNOWN` | 中断函数名拼错（`TIM2_IRQHandle`） | 签名合法，只是没人调用 |
| `ISR_VAR_NOT_VOLATILE` | 中断访问非 volatile 全局（**含 extern 声明处**） | 语法正确，优化后读到旧值 |
| `TICK_CONFLICT` | HAL/FreeRTOS 工程里再调 `SysTick_Config()` | 编译通过，时基被打断 |
| `PRINTF_NO_REDIRECT` | 用了 `printf` 却没有 `fputc` 重定向 | Keil 不勾 MicroLIB 就是一片空白 |
| `PIN_MULTI_INIT` | 同一引脚在两个文件里各初始化一次 | 两个都编译通过，后者覆盖前者 |
| `ISR_BLOCKING` | 中断里调用 `HAL_Delay` / `printf` / 忙等 | 编译通过，中断里卡死 |
| `CLK_NOT_ENABLED` | 用了 TIM/USART/ADC/SPI/I2C/GPIO，但整份工程没有对应的 `__HAL_RCC_x_CLK_ENABLE()` | 编译、链接、烧录全过；HAL 卡在等待或寄存器写不进——**真机闭环第一次烧录失败就是这个**（缺 `__HAL_RCC_TIM2_CLK_ENABLE`）|
| `UART_IRQ_NOT_ENABLED` | 调了 `HAL_UART_*_IT(&huartN)`，但整份工程没有 `USART{N}_IRQHandler` 或 `HAL_NVIC_EnableIRQ(USART{N}_IRQn)` | 开机横幅照打（阻塞发送不受影响），发命令一点回应都没有；RXNE 中断进不来，回调永远不会被调——**反应力测试器真机踩的坑** |

```bash
python scripts/lint_csrc.py Core/Src/main.c Core/Src/gpio.c --family f1
python scripts/lint_csrc.py --dir Core/Src --json
```

**两条分寸**：

- 没有该家族向量表（**F1 / F4 / G0 已有表** —— F4 来自 `startup_stm32f401xc.s`、G0 来自 `startup_stm32g030xx.s` 逐项核对；**L0 无表**，也没有 L0 家族支持）时，向量名这条**跳过并明确说明**，不按空集合比对——
  缺数据默认"不确定"，不是"报错"（与 `checks.py` 的 `has_map` 同一原则）。
- `CLK_NOT_ENABLED` 只在**整份工程**都没有该外设的 `__HAL_RCC_x_CLK_ENABLE()` 时才报：CubeMX 常把 enable 写在 `stm32f1xx_hal_msp.c` 另一个文件里，单文件看会误报。
- `UART_IRQ_NOT_ENABLED` 同理：`USARTx_IRQHandler` 一般在 `stm32f1xx_it.c`、`HAL_NVIC_EnableIRQ` 在 `msp.c`，整份工程里有任一就不报；纯轮询 `HAL_UART_Receive` 不报。
- `printf` 的重定向常在另一个文件（`usart.c` 的 `fputc`），所以单文件检查会报、
  **全工程一起检查就不报**；这条只在 `lint_files()` 里做。

规则源自 `wdcjx/Embedded-programming` 的 `validate_generated.py`（MIT，898 行），
规则保留、实现重写——那套是独立的单文件校验器，这里要的是能被流水线 import 的一层。

**已接进流水线**：`scripts/emit_project.py` 生成完工程后自动跑 `report_tree()`
（跳过 `Drivers/ CMSIS/ Middlewares/ build/`），输出：

```
反向检查：未发现问题
源码纪律检查：未发现问题
```

> 第一次端到端跑就抓出一条误报：`USART1_IRQHandler` 里访问 `huart1` 被判成"非 volatile 全局"。
> HAL 句柄是 HAL 的 ISR 按设计访问的，CubeMX 从不声明它们 volatile——
> 所以 `*_HandleTypeDef` 已排除，否则每个 HAL 工程都会 FAIL。

## 五态输出：FAIL / RISK / UNKNOWN（不是「报错 / 提醒」两档）

2026-12-14 起，findings 的 level 从两档改成三档，对齐业界做法（参 `Austin176/ohmwatch`）：

| 我们的 level | 五态 | 含义 | 该做什么 |
|---|---|---|---|
| `error` | **FAIL** | 设计不成立 | 改设计（例如一个脚被两个外设占）|
| `warn` | **RISK** | 合法但要人工确认 | 人工拍板（例如多从设备共总线，地址要核）|
| `unknown` | **UNKNOWN** | **没查得了**（缺数据）| 补数据/补工具，**不能当通过** |
| （无 finding） | **PASS** | 该查的都查了，没发现问题 | — |
| 由调用方标注 | **NOT_APPLICABLE** | 该检查不适用于这张表 | — |

```
源码纪律检查：0 FAIL / 0 RISK / 1 UNKNOWN（无 FAIL 不等于通过：UNKNOWN 是没查得了）
  ? [VECTOR_TABLE_MISSING] l0: 没有 l0 家族的中断向量表，向量名核对已跳过（跳过 ≠ 没问题）
```

> 2026-12-16 补：F401CC 的引脚表已由 CubeMX db 生成（`mcu/f401cc.py`），所以「缺引脚表 → PIN_DATA_MISSING」的旧示例改成了仍成立的「缺向量表」（`--family g0`）。**2026-12-21 起 g0 也有向量表了**，示例改为 `--family l0`。

**改动本身很小，意义在这句**：以前「缺引脚功能表、跳过名实核对」写的是 `warn`，
读起来像"有点小问题"——它其实是"**没查得了**"。把 UNKNOWN 单列，才不会让人把"没查"当成"查过了没问题"。
回归测试：`tests/test_states.py`（7 条）。

## 没插板子也能跑（`verify_all.py` 的降级行为）

评委 clone 下来、手上没有板子时，`scripts/verify_all.py` **不会抛异常**：
它在烧录前先探测串口，探测不到就打印跳过、只报已完成的两项，并明确写「跳过 ≠ 通过」。

```
[1] 生成工程   ✅ USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1) ADC1(1 通道)
[2] 编译       ✅ 0 告警 — 180,127 字节
[3] 烧录

⚠️ 跳过：COM9 打不开，未检测到板子
   已完成：生成工程、编译。上板类检查需要硬件。

=== 计分卡（上板项跳过）===
  ✅ 生成工程
  ✅ 编译（0 告警）
  ⏭  烧录 / 上电横幅 / PWM·ADC 自测 / 回环 / 波形 / I2C / 压测：跳过（无板）

跳过 ≠ 通过：退出码 0，但不可据此认为验收通过
```

这条行为是刻意做的：**没有硬件时给一个可读的「跳过」，而不是把
`SerialException` 堆栈甩给用户**——堆栈看起来像工具坏了，跳过看起来像工具诚实。
插上板子后同一个命令会跑完整九项（`9/9` 计分卡）。

## 踩过的四个坑

| 坑 | 现象 | 正解 |
|---|---|---|
| HAL 文件名 | 找不到 `stm32f1xx_rcc.c` | 是 `stm32f1xx_hal_rcc.c` |
| 扩展模块 | `TIMEx_*` / `HAL_RCCEx_*` 未定义 | 要编 `tim_ex.c` / `rcc_ex.c` / `adc_ex.c` |
| SDK 的 it.c | 链接报 `hadc1` 未定义 | 它引用原工程句柄，改为自己生成最小中断实现 |
| `make \| tail` | 编译失败却报成功 | 管道退出码是 tail 的，要 `set -o pipefail` |

---

# 型号识别：引脚名相同 ≠ 同一个芯片

真实教训：那块四层徽章板的 MCU 引脚名是 `PA13/SWDIO`、`PA0/WKUP/ADC0`，
和 STM32F103 一模一样，工具就按 STM32 生成了 HAL 代码。
但网表 `PARTTYPE` 写的是 **CH32V203C8T6**——RISC-V。
**生成 STM32 代码给它：编得过、烧不进、跑不对。**

现在的行为：

| 情况 | 行为 |
|---|---|
| `STM32F103C8 / C6 / CB`（同 die 同 LQFP48） | 生成 |
| `STM32F401CC / F401CB`（Black Pill，UFQFPN48） | 引脚表 + **F4 生成已适配**（12-20）：`mcu/f401cc_af.py`（AF 号，STM32duino 生成自 CubeMX DB）、`clock_f4` + `sysclock_f4.c.in`（PLLM/N/P/Q → 84 MHz）、F4 HAL 模块/启动文件 → `arm-none-eabi-gcc` 编译 **0 告警**，app.elf text **58,288 B**；**12-26 首次上板 3/9**：生成✅ 编译 0 告警 181,318 B✅ 烧录 verify✅（STM32_Programmer_CLI），串口段待接线 |
| `STM32F103RB`（LQFP64）、`STM32F401RE` 等其它 F4 | **拒绝**，说明缺什么 |
| `CH32V203` / `GD32F103` / `APM32` / `AT32` | **拒绝**，说明引脚兼容但库不同 |
| 网表无 PARTTYPE（CLI 读出的 pins.json） | 按默认型号生成，但标注"⚠️ 未识别" |

```console
$ python scripts/emit_project.py --pins samples/555_badge/badge4.net --sdk ...
无法生成：器件型号为 CH32V203C8T6：CH32V203 是 RISC-V 内核，引脚名与 STM32F103 相同
但指令集与固件库完全不同；生成 STM32 HAL 代码能编过，却烧不进、跑不对
如果确认要用 STM32F103 生成，加 --mcu STM32F103C8Tx 显式指定（正确性由你负责）。
```

还有封装校验：LQFP48 只引出 PA0-15 / PB0-15 / PC13-15，
网表里出现 `PC0` 会被报出来，而不是硬生成一个不存在的脚。

---

## F4（STM32F401CC / Black Pill）：同一个生成器，第二个家族

```bash
python scripts/emit_project.py --pins samples/f103_diag/pins.json \
    --sdk E:/MCU/sdk/STM32CubeF4 --out build/f401 --mcu STM32F401CC
python scripts/verify_all.py --mcu STM32F401CC --port COMx          # 计分卡走 F4 分支
python scripts/check_compile.py --hal E:/MCU/sdk/STM32CubeF4 --mcu STM32F401CC   # -c 编译
```

F4 和 F1 的差异（不是改几个数字）：

| 项 | F1 | F4（F401CC） |
|---|---|---|
| 引脚复用 | AFIO 重映射（`__HAL_RCC_AFIO_CLK_ENABLE()`）| `GPIO_InitStruct.Alternate = GPIO_AFx_<inst>`；每脚×功能的 AF 号表 `src/first_light/mcu/f401cc_af.py`（23 脚 / 46 条；数据源 STM32duino `PeripheralPins.c`（由 CubeMX DB 6.0.180 生成）；脚本 `scripts/gen_af_f401_from_stm32duino.py`）—— **CubeMX 的 F401 XML 里没有 AF 号** |
| 时钟 | PLLMUL（`HSE×9`）| `clock_f4.plan_f4` → PLLM=25 / PLLN=336 / PLLP=4 / PLLQ=7 → 84 MHz / USB 48 MHz；模板 `templates/sysclock_f4.c.in` |
| ADC | `RCC_PeriphCLKInitTypeDef.AdcClockSelection`、`ADC_SAMPLETIME_55CYCLES_5`、`ADC_REGULAR_RANK_1` | `ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4`、`ADC_SAMPLETIME_56CYCLES`、`Rank = 1`、另填 Resolution / EOCSelection / DMAContinuousRequests |
| DMA 接收 | `DMA1_Channel5`、`DMA_FLAG_HT5` | `DMA2_Stream2` + `DMA_CHANNEL_4`、`__HAL_DMA_GET_HT_FLAG_INDEX(&g_hdma_rx)`；`dma_rx.c.in` 用 `{{DMA_*}}` 占位符参数化 |
| 文件 / 库 | `stm32f1xx_it.c`、`system_stm32f1xx.c`、`startup_stm32f103c8tx.s`、`STM32F1xx_HAL_Driver` | `stm32f4xx_it.c`、`system_stm32f4xx.c`、`startup_stm32f401xc.s`、`STM32F4xx_HAL_Driver` |
| csrc 向量表 | `F1_MD_VECTORS` | `F4_F401_VECTORS`（56 个 IRQ，`startup_stm32f401xc.s` 逐项）；G0：`G0_G030_VECTORS`（23 个 IRQ，`startup_stm32g030xx.s` 逐项，12-21 补）|

实测（12-20，WSL `arm-none-eabi-gcc` 13.2.1，`-Wall -Wextra`，生成代码 0 告警）：

| 变体 | app.elf text |
|---|---|
| 基础（USART1+I2C1+TIM2 PWM）| **58,288 B** |
| + ADC 自测（TIM3 TRGO → ADC1）| **64,316 B** |
| + DMA 接收（`--rx dma`）| **65,548 B**（顺手修了 DMA 模式原有的 3 条告警：`probe_dma_idle_handler` 前向声明、`probe_rx_start` unused）|
| 2 通道 ADC（scan 模式）| **64,348 B** |
| `verify_all.py --mcu STM32F401CC --port COM99` | 生成 ✅ 编译 ✅（无板 → 跳过上板项）|

**没有上板**（没有 F4 板）。板子 = WeAct STM32F401CCU6 Black Pill（¥20–35，HSE 25 MHz）。

---

## 真机验证（2026-12-09，不是编译通过，是跑起来了）

```
[1] 生成工程   9 引脚 / 1 器件 / USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1,CH2)
[2] 编译       ✅ app.hex 147,277 字节，0 warning
[3] 烧录       ✅ Verification...OK  Checksum 0x004F4F9A
[4] 上电自检   ✅ [first-light] OK mcu=STM32F103C8 pins=9 periph=USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1,CH2)
```

硬件：蓝板 STM32F103C8T6 + ST-Link V2 + CH340（PA9/PA10，115200 8N1）。

**2026-12-20 复验（`verify_all.py --port COM7`，真板，退出码 0）→ 计分卡 9/9**：生成工程 ✓ · 编译 0 告警 ✓ · 烧录 Verification OK（Checksum 0x0061CE56）✓ · 上电横幅 ✓ · PWM/ADC 自测 **999Hz/51%（误差 0.10% / 1 点，sysclk=72MHz）** ✓ · USART 回环 ✓ · 波形 512 点（1–4095）✓ · I2C 扫描 `I2C:END:0:112` ✓ · 4096 字节压测（计数 4098 / 溢出 0）✓。

### 这一步挖出一个"编译器永远发现不了"的 bug

第一次烧录后串口**只收到 1 个 0x00 字节**。用已知能工作的固件（听诊器 v4）做对照，
串口应答正常 —— 说明接线没问题，问题在自己的生成代码。

原因：`HAL_UART_Init()` 会调用弱函数 `HAL_UART_MspInit()`，
**CubeMX 工程里那里才有 `__HAL_RCC_USART1_CLK_ENABLE()`**。
工程生成器没复制 `stm32f1xx_hal_msp.c` 也没生成它，于是往**时钟没开**的寄存器写配置：
不报错、不工作、串口一个字都不发。编译零告警，上板才发现。

修法：`MX_Periph_GPIO_Init()` 里补齐外设时钟（AFIO + USART/I2C/TIM/ADC），
并加了一条测试钉住——这个坑不会再回来。

> 教训写在这里：**"零告警编译通过"离"能跑"还差一次上板。**
> 这也是为什么端到端脚本宁可多花 5 秒烧一次，也不满足于 `make` 成功。

---

## 硬件回环自测：让生成的固件自己证明设计值

这块板上 PA0（定时器 PWM 输出）与 PA1（ADC 输入）焊了短接线，
所以生成的固件可以**自己量自己**：按已知采样率采一段，数上升沿求频率，
用均值与摆幅求占空比，把实测值和设计值并排打出来。

```bash
python scripts/e2e.py --pins samples/f103_diag/pins.json --sdk E:/MCU/projects/F103_Diag \
    --selftest --roles '{"PA1":"ADC1_IN1"}' --flash --verify
```

实测两个设计点，都精确对上：

| 设计值 | 实测 | 摆幅 |
|---|---|---|
| 1000 Hz / 50% | **1000 Hz / 50%** | 4090 |
| 3000 Hz / 25% | **3000 Hz / 25%** | 4090 |

这比"打印了一行字"强一层：不只证明固件在跑，还证明**它跑出了设计值**。

### 频率为什么用首尾边沿算

第一版是"数上升沿个数 × 采样率 ÷ 点数"，512 点 / 20 kHz 的窗长下一档就是 39 Hz，
1000 Hz 被读成 976 Hz——看着像硬件不准，其实是量法的锅。
改成 `(边沿数-1) × 采样率 ÷ (末边沿下标-首边沿下标)` 之后误差落到 0。

### 又抓到一个"编译期看不见"的 bug

第一次自测返回 `amp=14`（几乎没摆幅）。查生成代码发现：

```c
/* 启动：HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1); */
```

**PWM 启动语句是注释掉的** —— `emit_peripherals` 把它写成注释，那是给
"复制片段进别人工程"的场景用的；完整工程里必须真的启动，否则引脚一直是低电平。
现在 main 里会真正调用，并加了测试钉住：注释里出现不算，必须是执行语句。

---

### DMA 接收：三个版本，两个真 bug（全过程留档）

生成器支持两套接收方案（`--rx irq|dma`）。DMA 版：USART1_RX → DMA1_Channel5 循环搬运，
HT/TC/IDLE 三种事件切帧后搬进环形缓冲。

**最终结果（第三版，4096 字节，同一块板）：**

| 波特率 | 中断版 | DMA 版 |
|---|---|---|
| 115 200 | ✅ 零丢失 349 ms | ✅ 零丢失 349 ms |
| 230 400 | ✅ 零丢失 175 ms | ✅ 零丢失 175 ms |
| 460 800 | ✅ 零丢失 88 ms | ✅ 零丢失 88 ms |
| 921 600 | ✅ 零丢失 48 ms | ✅ 零丢失 48 ms |
| 1 500 000 | ✅ 零丢失 31 ms | ✅ 零丢失 31 ms |

五档固件计数全部 **4098**、溢出 **0**、字节和双向一致。

**2026-12-11 20:12 复验（DMA 第三版，`verify_all.py --port COM9 --rx dma`）：**

```
[8] 4096 字节压测   ✅ UART 零丢失 — 计数 4098 / 和 313483 / 溢出 0

=== 计分卡 9/9 ===
  ✅ 生成工程   ✅ 编译（0 告警）  ✅ 烧录校验
  ✅ 上电横幅   ✅ PWM/ADC 自测    ✅ 回环（收方向）
  ✅ 波形导出   ✅ I2C 扫描        ✅ UART 零丢失

退出码 0
```

复验时确认编译产物里确实是 DMA 路径（`g_dma_idx` / HT·TC 语义 / `__HAL_LINKDMA` 均在 `Core/Src/main.c`），
不是回退成了中断版。

**可复现的硬证据（复验时原文输出）：**

```
Device family : STM32F10xx Medium-density
Verification...OK
Programmed memory Checksum: 0x00629E4C

收到横幅: [first-light] OK mcu=STM32F103C8 pins=9
          periph=USART1(TX+RX) I2C1(SCL+SDA) TIM2(CH1) ADC1(1 通道)

PWM/ADC 自测 — 999Hz/51%（误差 0.10% / 1 点，sysclk=72MHz）
波形导出 — 512 点，1–4093
I2C 扫描 — I2C:END:0:112
```

> 换一块板子复现时，`Programmed memory Checksum` 若不同，说明编译产物不一致（工具链版本或代码改动），
> 不是烧录失败——先比这个数，再查别的。

#### 第一版 · 只靠 IDLE 切帧 → 4096 字节只搬进 2 个

循环 DMA 一直在覆写 256 字节缓冲，而 IDLE 要等总线空闲才来。
等它来时剩余计数已绕回，`pos` 与 `last` 相等，"搬一段"退化成"搬 0 个"。**必须加 HT/TC。**

#### 第二版 · 加了 HT/TC，但位置仍用环形下标 → 460 800 以上重复搬运

| 波特率 | 期望计数 | 实测计数 |
|---|---|---|
| 460 800 | 4098 | **4354**（多 256）|
| 921 600 | 4098 | **4389**（多 291）|
| 1 500 000 | 4098 | **4610**（多 512）|

原因：`last` 与 `pos` 都在 `0..255` 的同一空间里比较。中断一延迟、计数绕圈，
"绕回"与"追平"无法区分，同一段被搬第二次。

#### 第三版 · 改用「缓冲内已消费下标」，绕回由 TC 显式接管

```c
static volatile uint16_t g_dma_idx;   /* 缓冲内已搬走的下标 */

static void probe_dma_drain_to(uint16_t pos) {
  while (g_dma_idx != pos) {
    probe_rx_push(g_dma_buf[g_dma_idx]);
    g_dma_idx = (g_dma_idx + 1u) % DMA_RX_SZ;
  }
}
/* HT → drain_to(128)；TC → drain_to(0)；IDLE → drain_to(256 - 剩余计数) */
```

下标**单调前进**，绕回不再靠推断，而由 TC 中断显式把 `pos` 置 0。

#### 还修了一个更隐蔽的竞态

USART(IDLE) 与 DMA(HT/TC) 是两个中断。原来 USART 抢占优先级 1、DMA 为 2——
**IDLE 会打断正在搬运的 DMA 中断**，两边同时改同一个下标，
这本身就是第二版重复搬运的根因之一。现在两者**同优先级**，靠"不互相抢占"保证原子性。

#### 教训

**同一份数据被搬两次，比丢更难看**：丢字节能靠计数发现，重复要靠字节和对账才能发现。
两次都只有上板压测才暴露——编译、单元测试、静态检查一个都发现不了。

---

---

### 带宽上限：零丢失一直到 1.5 Mbps

"115200 零丢失"只说明够用，不说明**多快开始丢**。`scripts/baud_sweep.py` 把波特率往上推，
找出拐点（每个波特率重新生成固件，波特率是编译期参数）：

| 波特率 | 4096 字节结果 | 灌完用时 | 理论用时 |
|---|---|---|---|
| 115 200 | ✅ 零丢失 | 349 ms | 356 ms |
| 230 400 | ✅ 零丢失 | 174 ms | 178 ms |
| 460 800 | ✅ 零丢失 | 89 ms | 89 ms |
| 921 600 | ✅ 零丢失 | 49 ms | 45 ms |
| 1 500 000 | ✅ 零丢失 | 33 ms | 27 ms |

用时随波特率成比例下降（每翻一倍减半），说明瓶颈在链路而不是固件——
**接收路径在 1.5 Mbps 下仍然一个字节不丢**。

（端口上限取决于 CH340，再往上要换 USB-UART。）

---

## 第二种输入：CubeMX `.ioc`

原来只吃嘉立创 EDA 的网表/引脚表。现在同一个生成器也能直接吃 **STM32CubeMX 工程**：

```bash
python scripts/emit_project.py --pins samples/cubemx_demo/demo.ioc     --sdk E:/MCU/projects/F103_Diag --out build/out --build
```

`.ioc` 是 INI 风格，只取「引脚 → 信号」：

```
PA9.Signal=USART1_TX     →  PA9 → USART1_TX
PB6.Signal=I2C1_SCL      →  PB6 → I2C1_SCL
PA0-WKUP.Signal=TIM2_CH1 →  PA0 → TIM2_CH1（后缀 -WKUP 自动剥掉）
```

网络名直接采用 CubeMX 的信号名——它本来就是这个引脚的功能，比人工起的
网络名更可靠，角色判定正好认得这些词。

实测（`samples/cubemx_demo/demo.ioc`，6 个引脚、无 ADC）：
`text 56,192 / data 108 / bss 3,172`，hex 158,437 字节，0 告警。

**顺带修了一个真 bug**：没有 ADC 时自测会跳过，波形缓冲 `g_st_buf` 就没定义，
但波形导出探针还在引用它 → 链接前就编译失败。现在按「有没有 ADC」生成两种版本。

---

## 双向：`.ioc` 也能导出

正向已经支持（CubeMX `.ioc` → 固件）。反向也补上了：网表 / 引脚表 → `.ioc`，
让嘉立创 EDA 画的板子能在 CubeMX 里接着配。

```bash
python scripts/export_ioc.py --pins samples/f103_diag/pins.json --out out/diag.ioc
```

CubeMX 的 `.Signal=` 写的是**引脚功能名**（`USART1_TX`），不是网络名，所以要推：

| 网络名 | 推导结果 | 依据 |
|---|---|---|
| `USART1_TX` / `I2C1_SCL` | 原样 | 本身就是合法功能名 |
| `UART1_TX` / `PB6=SCL` | `USART1_TX` / `I2C1_SCL` | 简写反推 |
| `PWM_OUT` / `ADC_IN` | `TIM2_CH1` / `ADC1_IN1` | 语义关键词 → 该脚上的同类功能 |
| `LED_PC13` | `GPIO_Output` | 名字性质 |
| 认不出 | `GPIO_Input` | **不猜外设**——把 TX 猜成 RX 比留成 GPIO 难查得多 |

实测 `samples/f103_diag/pins.json`：7 个引脚 → 6 个配成外设 + 1 个 GPIO，
导出的 `.ioc` 再喂回生成器，识别结果与原始输入**完全一致**
（USART1 TX+RX、I2C1 SCL+SDA、TIM2 CH1、ADC1 IN1）。
电源脚 VDD/VSS 不导出——CubeMX 的 `.ioc` 本来就不记它们。

---

## 失败归因：跑不对时，它先判断"是谁的错"

Agent 闭环最容易做错的一件事：**实测不达标就让模型去调数字**。

本项目实测踩过的三个坑，改数字一个都修不好：

| 真实现象 | 真实原因 | 让模型调数字会怎样 |
|---|---|---|
| `amp=14` | `HAL_TIM_PWM_Start` 被注释掉 | 占空比 50%→60%→70%，越调越离谱 |
| 2000 Hz 实测 1333 Hz | 定时器时钟写死 72 MHz，实际 48 MHz | 把 pwm_hz 改成 3000，把生成器的错算进参数里 |
| 75% 实测 80% | 采样率与 PWM 频率成整数比，只扫到一段相位 | duty 改 70%，实测 75%，碰巧对了，换频率又错 |

所以加了 `src/first_light/diagnose.py`：实测回来先归因，再决定动不动参数。

| 归因 | 含义 | 处置 |
|---|---|---|
| `GEN` | 生成器错了 | **不调数字，去修代码**（时钟/启动/GPIO/采样率） |
| `PARAM` | 需求本身要的值超范围 | 才允许模型微调参数 |
| `HW` | 板子/接线问题 | 不调任何东西，报给人 |
| `OK` | 在容差内 | 不折腾 |

判定规则都带证据，例如时钟错的那条：

```
measured/design = 0.6665，与 TIMxCLK 比 0.6667 吻合
设计 2000 Hz → 实测 1333 Hz
处置：从 APB 分频真实推出定时器时钟（APB1 分频≠1 时 TIMxCLK=PCLK1×2）
```

实测三条旧坑的归因结果（`tests/test_diagnose.py` 11 项，全部来自真实日志）：

```
PWM 没启动          → GEN  PWM 没有真正启动，ADC 采到的几乎是直流
时钟写死72（实际48）  → GEN  定时器时钟算错（PWM 频率按错误的 TIMxCLK 计算）
采样相位整数比        → GEN  占空比偏差来自采样率与 PWM 频率成整数比（相位没扫开）
正常                → OK   达标
```

**一条硬约束**（`test_generator_bug_never_proposes_new_params`）：
归因为 `GEN` 时 `fix_params` 必须是空的——不许把 bug 用改数字的方式掩盖成巧合。

---

## 第二个目标平台：ESP-IDF

同一个引脚表，也能生成 ESP32 工程：

```bash
python scripts/emit_esp_idf.py --pins samples/esp32_demo/pins.json --out build/esp32
```

产物是标准 IDF 工程（`CMakeLists.txt` + `main/main.c` + `main/CMakeLists.txt` + `sdkconfig.defaults`）。

### 为什么不能照搬 STM32 那套

STM32 的引脚功能**焊死在硅片上**：PA9 只能是 USART1_TX 那一小组功能，所以"推断功能"＝在 AF 表里选一个。

ESP32 用 **GPIO 矩阵**，几乎任何脚都能路由到任何外设，功能由软件定。
于是这里真正的问题不是"这脚能干什么"，而是"**这脚能不能用**"：

| 脚位 | 限制 | 后果 |
|---|---|---|
| GPIO6–11 | SPI flash 专用 | 占用即无法启动 |
| GPIO34–39 | 只能输入 | 配成输出静默无效，灯不亮也查不出 |
| GPIO0/2/12/15 | strapping | 上电瞬间电平影响下载模式 |
| GPIO1/3 | UART0 | 占用后可能连不上串口 |

**这些错编译器一个都不报**，所以生成器自己拦，并把原因写进代码注释。

### 三条硬规矩

1. **不许编造映射**：`PA9` 不会变成 ESP32 的某个 GPIO。认不出就跳过并写明"需人工指定 GPIO 编号"。
   （第一版曾经从网络名抓数字，把 `UART1_TX` 当成 GPIO1——凭空捏造，比拒绝生成危险得多。）
2. **只输入脚是合法 ADC 脚**：GPIO34–39 支持 ADC1，不能一刀切跳过；只有挂了输出负载才算错。
3. **词元匹配，不用子串**：`EN` 会命中 `SENSE`，把 `BAT_SENSE` 判成输出负载。

### 验证到哪一层

| 层 | 状态 |
|---|---|
| 生成工程结构 | ✅ |
| **gcc 真编译**（按 IDF 真实签名写桩头文件，`-Wall -Wextra -Werror`）| ✅ 通过 |
| 真实 ESP-IDF 工具链（`idf.py build`） | ✅ **通过**（2026-12-20，IDF **v5.5.7** / target esp32）：`first_light.bin` **168,672 B**（`0x292e0`），bootloader + partition-table 齐，app 分区余 84%。见 [`docs/esp_idf_build_20261220.md`](docs/esp_idf_build_20261220.md) |
| 上板实测 | ⚠️ 未做（无 ESP32 开发板）|

注：`samples/esp32_demo` 里 `GPIO6 (FLASH_CS)` 占了 SPI flash 脚 —— 生成器已标「无法启动」并跳过；
所以「编译通过」≠「这块板子能跑」。

---

## 多模型交叉校验：24 条样例，7 家全对 —— 这说明题目太容易

赛制只要求"每家跑通、同一家只计一次"。但"都通过"是个很弱的结论：
它说不出**它们各自强在哪、弱在哪**。所以把同一组样例喂给所有模型，看分歧。

```bash
python scripts/cross_model.py                       # 探所有有密钥的厂商
python scripts/cross_model.py --timeout 180 --max-tokens 4000
```

### 结果（2026-12-11，24 条样例：英文命名 9 + 中文命名 15）

| 厂商 | 全部 | 英文命名 | 中文命名 |
|---|---|---|---|
| DeepSeek | **24/24** | 9/9 | 15/15 |
| 智谱 GLM | **24/24** | 9/9 | 15/15 |
| 阿里通义 | **24/24** | 9/9 | 15/15 |
| 月之暗面 Kimi | **24/24** | 9/9 | 15/15 |
| 火山方舟 | **24/24** | 9/9 | 15/15 |
| 腾讯混元 | **24/24** | 9/9 | 15/15 |
| 硅基流动（聚合，不计入厂商数）| **24/24** | 9/9 | 15/15 |

**全对 24 条，分歧 0 条，全错 0 条。**

### 这个结果该怎么读

**这不是"我们的工具很准"，而是"这套题已经没有区分度了"。**

24 条样例里最难的也就是中文网络名（`蜂鸣器`、`限位开关`、`编码器A相`），
而 2026 年的通用模型对这类常识判断已经饱和。一个所有模型都满分的基准，
测不出任何东西——**继续加同类题只是重复劳动**。

真正有用的信息在失败模式里（见下），不在正确率里。

### 过程中修掉的三类失败（不是模型不行，是我们参数给错了）

| 现象 | 真因 | 修法 |
|---|---|---|
| Kimi 返回空正文（`finish_reason=length`，5782 字推理被截断）| **推理模型**先花大量 token 在 reasoning 上，`max_tokens=1500` 不够 | 提到 4000 |
| 火山方舟 / 硅基流动 超时 | 90 秒对这两家太紧 | 提到 180 秒 |
| 腾讯混元 回复无法解析 | 回复格式与期望不同（已留存原始文本，待查）| 提高预算后自然通过 |

**修完 7 家全部 24/24。** 也就是说前面那批"失败"全是采样参数问题——这一点值得单独记：
**用自己的预算去衡量别人的能力，结论会完全是错的。**

### 下一步：换题，不是加题

要真的区分模型，题目得从"判方向"升级成"辨矛盾"：

| 题型 | 例子 | 正解 |
|---|---|---|
| 名实不符 | 网络名 `UART_TX`，脚是 PA0（无 USART 功能）| 报错，不要硬配 |
| 禁区冲突 | 网络名 `LED`，脚是 PB2（BOOT1）| 拒绝，不许当普通 IO |
| 上下文歧义 | `按键` 但外部已有上拉 | 内部上拉应关掉 |
| 负样本 | `预留` / `TEST_POINT` | 不能配成任何外设 |

这四类正是本项目 `NET_FUNC_MISMATCH` / `PIN_CONFLICT` 已经会拦的东西——
把检查能力变成**考题**，比再让模型判一遍方向有意义得多。

数据：`docs/cross_model.json`（含逐题矩阵与失败原因）。

---

## 让模型解陷阱题：26 条里，区分度是真的

24 条方向判断题 7 家全对（见上一节）——"判方向"饱和了。
换成"辨矛盾"的 26 条陷阱题，同一张引脚表换个问法，结果立刻分开。

```bash
python scripts/bench_traps.py                  # 规则基线（零 API）
python scripts/bench_traps_llm.py --provider deepseek zhipu qwen kimi ark hunyuan siliconflow \
        --timeout 423 --max-tokens 32000       # 模型侧；推理模型要给足预算
python scripts/bench_traps_llm.py --provider qwen --repeat 3   # 采样敏感时取中位
```

### 结果（2026-12-11，26 条题，同一题面，同一批次）

| 厂商 | 得分 | 失分在哪 |
|---|---|---|
| 硅基流动（聚合，不计厂商数） | **26/26** | — |
| DeepSeek | **26/26** | — |
| 智谱 GLM | **26/26** | — |
| 月之暗面 Kimi | **25/26** | T05 |
| 火山方舟 | **25/26** | T05 |
| 腾讯混元 | **25/26** | T05 |
| 阿里通义 | **15/26** | 漏 9 道名实不符 + T05 + T25 误报 |

**规则基线 26/26。**

### 逐题矩阵（✓ 对 / ✗ 错）

| 题 | 期望 | kimi | deepseek | qwen | ark | hunyuan | zhipu | siliconflow |
|---|---|---|---|---|---|---|---|---|
| T01 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T02 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T03 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T04 | PIN_CONFLICT | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T05 | BUS_SHARED | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ | ✓ |
| T06 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T07 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T08 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T09 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T10 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T11 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T12 | PIN_CONFLICT | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T13 | BUS_SHARED | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T14 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T15 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T16 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T17 | PIN_CONFLICT | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T18 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T19 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T20 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T21 | BUS_SHARED | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T22 | PIN_CONFLICT | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| T23 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T24 | NET_FUNC_MISMATCH | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T25 | NONE | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| T26 | NONE | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

### 五条结论

**1. 区分度是问法带来的，不是题量。**
同一张引脚表，问"该怎么配"时 7 家满分；问"哪里配错了"时最差只有 15/26。
**模型擅长生成，不擅长否定**——这是这段时间最有用的一条观察。

**2. 通义（15/26）的失分是系统性的，不是抖动。**
9 道"名实不符"题**全错**，答案基本是 `NONE`：它默认"网络名和引脚不冲突"，
从不做名字↔功能的交叉核对。这类模型写代码很漂亮，但审不出
"名字说 ADC、脚上没有 ADC"这种**沉默错误**——那种错要等上板量到悬空电平时才暴露。
T25 上它更典型：本该"跳过核对"，却凭空编了一个 `PIN_CONFLICT`。

**3. T05 被 4 家漏报，这是口径差异，不是能力差距。**
三个器件共用一条 I2C——**合法**。我们期望 `BUS_SHARED`，是因为工具要提醒"地址别撞"；
模型答 `NONE` 也不算错，它只是没把"需要人工确认"当成问题。
**这条题保留，但结论里必须单列**：它测的是产品口径。

**4. 同一家同题多次，差 1 题。**
通义三轮 15 / 16 / 15（26 题口径），火山三轮全是 25/26。
所以**要么固定参数跑多次取中位，要么别把 1 题的差说成能力差距**。

**5. 规则仍然全对，所以模型的价值不在"检查"。**
26 条规则全中；模型只在这三处有价值：中文语义、非标准命名、以及**解释为什么错**
（本项目 `diagnose` 干的就是这件事）。这条结论比"模型都很强"有用得多。

### 这一轮压出来的四个真问题

| 问题 | 怎么暴露的 | 处理 |
|---|---|---|
| 规则里**完全没有 ADC 这一族** | T10：`BAT_ADC` 接 PA9（无模拟通道）却放过去 | `_NET_HINTS` 补 `ADC` |
| 规则里**没有 CAN 这一族** | T18：`CAN_TX` 接 PA9（F103 的 CAN 只在 PA11/PA12） | 补 `CAN`，并写明**故意不加** USB/SWD/I2S 的理由 |
| **缺数据被当成"功能不存在"** | T25/T26：F401/G030 没有功能表，原逻辑会把每个带 TX/SCL/PWM 的脚都判成错 | 按"型号有没有功能表"判定；没有表 → 发 `PIN_DATA_MISSING` 告警并跳过核对 |
| T07 是**送分题** | 正解写成 `[]` 却没标 `expect_none`，评分按"无要求"处理，怎么答都对 | 补标记 + 加测试锁死"空正解必须显式标注" |

> 第一条和第三条最值钱：**扩题集的目的是让题把规则打穿。**
> 如果只加题不加检查，26 条也能全绿——那只是自己给自己判分。

---

## 第三种形态：MCP Server

Skill 是"写给 Agent 看的说明书"，MCP 是"Agent 能直接调的工具"。两者不同：

```bash
python scripts/mcp_server.py             # stdio 模式，接进任意 MCP 宿主
python scripts/mcp_server.py --selftest  # 本地走一遍握手与调用
```

**零依赖**：MCP 的传输层就是 JSON-RPC 2.0 over stdio，手写约 200 行，
不为它引入 SDK 依赖树——这个仓库全程只用标准库，理由是"评委 clone 下来就能跑"。

### 八个工具（5 个做事 + 3 个只读审计）

| 工具 | 作用 | 备注 |
|---|---|---|
| `read_pins` | 读工程，回报器件/引脚/网络/型号 + 反向检查 | 不生成任何东西 |
| `generate` | 生成 STM32 或 ESP32 工程 | `target=stm32` 需 `sdk` |
| `diagnose` | 设计与实测对比后归因 | 返回 `may_tune_params`，GEN 时为 false |
| `bench` | 跑陷阱题基线（26 条）| 默认只跑规则（零成本）；跑模型需 `confirm_cost=true` |
| `verify` | 烧录 + 九项验收 | **需要 `confirm_board=true`** |
| `check_design` | 结构化反向检查：每条 Finding 的 `code/level/state/target/message/evidence` + 五态计数 | 只读（`read_pins` 的详细版）|
| `diff_revisions` | 改板回归：`moved/added/removed` → DRIFT + 「旧固件还写着的脚」| 只读（= `revdiff`）|
| `lint_csrc` | 源码纪律检查（8 条规则），对 `.c/.h` 或工程目录（自动跳过 Drivers/build）| 只读（= `csrc`）|

> 后 3 个是 2026-12-24 加的：同赛道 OhmWatch 有 18 个工具，我们之前只有 5 个，
> 补齐的是**已有能力（checks / revdiff / csrc）的对外开口**，没有为凑数新造逻辑。

### 修复验收：`verify_fix`（告警归零 ≠ 修好了）

```bash
python scripts/verify_fix.py --before <修前> --after <修后>     # 退出码 0 仅 PASS
```

把修前/修后两棵树各跑一遍 8 条规则，给 `resolved / remaining / new`；另抓三种假修复——**删函数**、**删文件/代码骤减**、**塞抑制注释**（`// csrc-ignore`、`#if 0`）。四档：`PASS / REMAINING / NEW / SUSPECT`。详见 [`docs/verify_fix.md`](docs/verify_fix.md)。

### 改板回归：`revdiff`（改板后旧固件不会自己知道脚换了）

```bash
python scripts/diff_revisions.py --a <旧 pins.json> --b <新 pins.json>   # 退出码 1 = 有漂移
python scripts/diff_revisions.py --a ... --b ... --roles <revB roles.json> --out out/revb_init.c
```

按网络逐条对比两版引脚表：`moved`（同一网络换了脚）/ `added` / `removed`。
`moved` 或 `removed` → **DRIFT**（退出码 1），并列「**旧固件还写着的脚**」；
只有 `added` → PASS（旧接线没动）。样例 `samples/f103_diag` → `samples/f103_diag_revb`：6 个网络换脚
（LED PC13→PB13、PWM PA0→PA8、USART1→USART2、I2C1→I2C2）。详见 [`docs/revdiff.md`](docs/revdiff.md)。

### 上板类工具的人工闸门

`verify` 没有 `confirm_board` 时直接拒绝：

```json
{"error": "拒绝执行：上板操作需要 confirm_board=true，且该参数必须由人给出。",
 "hint": "让用户确认板子已插好、可随时断电；由人明确同意后，再在调用参数里传 confirm_board=true。"}
```

MCP 的调用方是**模型**。让模型可以无确认地烧写真实板子，是危险的默认值——
所以这条闸门放在**服务端**，不指望宿主自觉。

### 花钱类工具用同一道闸门

`bench` 默认只跑规则侧（26 条、毫秒级、零成本）。要它调用厂商模型评测，
必须显式放行费用：

```json
{"error": "拒绝调用模型：会产生 API 费用且耗时数分钟，需要 confirm_cost=true。",
 "hint": "先告诉用户将调用哪几家、大概花费多少；由人明确同意后，再在参数里传 confirm_cost=true。"}
```

实测三条路径：不带 `providers` → `26/26`；带 `providers` 不确认 → 拒绝（但仍返回规则结果）；
确认后 `["deepseek"]` → `26/26，wrong=[]`。

**同一个原则**：凡是会让机器产生费用或物理动作的能力，闸门放服务端，参数由人给出。

### 三种形态的分工

| 形态 | 谁用 | 解决什么 |
|---|---|---|
| **CLI 脚本** | 人 | 逐个动作可控、可脚本化 |
| **Skill**（`skills/first-light/`）| 支持 Skill 的 Agent | 知道"什么时候该用我、按什么顺序做" |
| **MCP Server**（本文）| 支持 MCP 的 Agent | **直接调工具**，不用拼命令行 |

---

## 完整闭环（Workflow）：需求 → 生成 → 上板 → 归因 → 修 → 复跑

```bash
PYTHONPATH=src python scripts/workflow.py --需求 "1 kHz、占空比 50%" --port COM9
```

需求解析是**确定性**的（正则，不经模型），所以结果可复现；
每一步都留痕到 `logs/workflow/<时间>.json`。

### 为什么要有故障注入

一个"永远通过"的闭环证明不了任何事。`--inject` 在**生成出来的代码上**做一次单点破坏
（不动生成器本身），复现真实 bug 的表现，然后验证三件事：
它能不能发现 → 归因对不对 → **会不会错误地靠调参数蒙过去**。

### 实测两次（真机，COM9 + ST-Link）

**① `--inject stuck_pwm`**（等价于 `HAL_TIM_PWM_Start` 被注释掉）

```
[1] 第 1 轮  →  SELFTEST measured=0Hz amp=14
    归因：GEN — PWM 没有真正启动，ADC 采到的几乎是直流
    处置：查 HAL_TIM_PWM_Start / GPIO 是否 AF_PP / MX_TIMx_Init 是否被调用
[6] 修复：还原被破坏的那一行（GEN 归因不调参数）
[7] 第 2 轮  →  SELFTEST design=1000Hz/50% measured=999Hz/51% amp=4095
    归因：OK — 达标
```

**② `--inject wrong_psc`**（预分频写大一倍）

```
[1] 第 1 轮  →  SELFTEST design=2000Hz/40% measured=1000Hz/39%
    归因：GEN — 频率恰为设计值的 1/2（或 2 倍）：定时器时钟或 PSC/ARR 算错
    处置：两处都要查 —— ① TIMxCLK 是否按 APB 分频真实推出 ② PSC/ARR 是否算错或溢出
[7] 第 2 轮  →  SELFTEST design=2000Hz/40% measured=1996Hz/40%
    归因：OK — 达标
```

### 一个诚实性细节：归因不能武断

第 ② 条最初报的是"**定时器时钟算错**"，但实际原因是 PSC 写大了一倍。
频率恰为 1/2 时两种原因都可能，指名道姓会把人引向错误的位置。
现在这一类报中性结论（"时钟或 PSC/ARR"），只有 0.667 这种**只可能来自时钟**的比例才点名。

代码：`scripts/workflow.py`；归因规则：`src/first_light/diagnose.py`。

---

## 作为 Agent Skill 使用（AI Agent 赛道）

这个项目不只是 12 个脚本——它被写成了一个**可被编码智能体直接调用的 Skill**。

```bash
python scripts/install_skill.py --list        # 看有哪些宿主可装
python scripts/install_skill.py               # 装到 Claude Code（用户级）
python scripts/install_skill.py --project     # 装到本仓库 .claude/skills
```

装好之后，对 Agent 说一句 **「帮我把 samples/f103_diag 点亮」**，
它会自己走完：环境自检 → 取源 → 反向检查 → 生成 → 编译 → （问你要不要上板）
→ 不达标则归因。中间不需要你报参数。

### 三个文件分工

| 文件 | 给谁看 |
|---|---|
| `skills/first-light/SKILL.md` | 支持 Agent Skill 的宿主（Claude Code 等）——触发条件、流程、边界、验收 |
| `AGENTS.md` | 读 AGENTS.md 的宿主（Codex / Cursor 等）——**只讲"哪些动作不许自己做主"** |
| `README.md` | 人——能力、数据、复现 |

### 为什么 AGENTS.md 单独写"不许做什么"

真板子会动、会烧、可能锁死。所以规则不是"要做什么"（那是 Skill 的事），
而是**硬边界**：不许自己烧板子、不许为了跑通放宽约束、不许把 GEN 当 PARAM 修、
不许编造型号与映射。

这一条源自另一个开源项目（reBot 乒乓球臂）的做法：它把"agent 不许自己动机器人，
必须先让用户把手放在急停上"直接写成了可执行条款。**AI 操作真实硬件时，这条比任何功能都重要。**

### 与官方 skill 的分工

官方 `easyeda-eprj3-skill` / `easyeda-cli-skill` 在**打样之前**（从电路定义生成工程）；
本项目在**打样之后**（板子回来第一次上电）。本项目直接调用官方 CLI 取数，
不自己解析 `.esch2`——**是上下游，不是竞品。**

---

## 反向验证：工具必须能说"这块板子有问题"

生成器天然乐观——给一张引脚表，它总能配出能编译的代码。但真实事故往往是**配置本身不成立**。
所以除了"生成成功"，还有一层反向检查（`src/first_light/checks.py`）：

```bash
python scripts/negative_cases.py     # 三条案例，3/3 达到预期，退出码 0
```

| # | 案例 | 期望 | 实测 |
|---|---|---|---|
| 1 | **引脚复用冲突**：PA9 同时被 USART1_TX 与 TIM1_CH2 占用 | 报错 | ✅ `✗ [PIN_CONFLICT] PA9: 同一个引脚被 2 个外设占用` |
| 2 | **网络名与功能不符**：叫 `UART3_TX`，却接在只有定时器的 PA0 | 报错 | ✅ `✗ [NET_FUNC_MISMATCH] PA0: 网络名含「UART」，但这颗脚上没有任何 USART 功能` |
| 3 | **多器件共用总线**：U1 与 U2 挂同一条 I2C1 | 提醒 | ✅ `! [BUS_SHARED] I2C1: 2 个器件位号共用` |

第三条是 `warn` 而不是 `error`：多从设备共总线本身合法，但地址必须互不冲突；
本工具不解析器件型号，判断不了地址，所以**只提醒、不替你决定**。

检查已经接进正常生成流程：`emit_project.py` 每次生成完都会打印反向检查结果。

### 一个必须防住的坑：误报比不报更糟

第一版接入时，真板子上的 PA10（USART1_RX）、PB6/PB7（I2C1_SCL/SDA）全被误判成"网络名不符"，
原因是模型字段取错、引脚功能表为空。

**用户看两次假警报就学会忽略告警，真问题反而会漏。**
所以现在有一条专门的测试（`test_real_sample_has_no_false_alarm`）：
真实样本必须**零发现**，谁改出误报谁红。

---

## 一键验收（提交前跑这一条）

```bash
python scripts/verify_all.py --port COM9
```

九项串成一条命令，**任一项失败退出码非 0**，可以直接挂进提交前检查：

```
✅ 生成工程        ✅ 编译（0 告警）
✅ 烧录校验        ✅ 上电横幅
✅ PWM/ADC 自测    ✅ 回环（收方向）
✅ 波形导出        ✅ I2C 扫描
✅ UART 零丢失

=== 计分卡 9/9 ===   退出码 0
```

真机输出（2026-12-10）：`999Hz/51%（误差 0.10% / 1 点，sysclk=72MHz）`、
波形 512 点 0–4093、`I2C:END:0:112`、压测计数 4098 / 和 313483 / 溢出 0。

---

## 中断接收 + 环形缓冲：把"会不会丢字节"变成数字

原来的接收是主循环里阻塞轮询（`HAL_UART_Receive`，10 ms 超时）。两次轮询之间到达的
字节会躺在 DR 寄存器里被下一个覆盖——**低速看不出来，一压就露馅**。

现在改成：中断只做"入队 + 重新武装"，主循环从环形缓冲取字节。

### 真机压测（4096 字节连续灌入）

| 项 | 结果 |
|---|---|
| 主机送出 | 4 096 字节 |
| 固件计数 | 4 098（含模式命令与 `C` 两个字节）|
| 字节和 | 主机 313 483 / 固件 313 483 ✅ |
| 溢出 | 0 |
| 判定 | **零丢失** |

```bash
python scripts/stress_uart.py --port COM9
```

判"没丢"的方法：**不逐字节比对**（丢一个字节后面全错位，比对会假报一堆不一致），
而是让固件自己算 `RXSTAT:<计数>:<字节和>:<溢出>`，主机用同一套数对账。

### 关于回显的一个发现

回显是逐字节原样发回，收发同速，**正好把 115200 的链路塞满、没有余量**，
所以开着回显压测时缓冲必然溢出（实测 4096 字节溢出 134 次）。
这不是接收路径的问题，是回显策略把链路占满了。所以压测用 `F` 关掉回显，隔离出接收路径。

### 溢出为什么压不出来

CH340 和 Windows 驱动自带几 KB 缓冲，主机"不读"其实还是被它们吞掉了，
所以在这个平台上很难把固件那 1 KB 环形缓冲压爆。脚本会如实报告"没压出溢出"，
不编一个数字出来。

---

## 在线探针：串口就是一个示波器

生成的固件在主循环里响应三个字节命令，**不用示波器、不用逻辑分析仪**：

| 命令 | 动作 | 用途 |
|---|---|---|
| `D` | 吐出刚才自测采到的 512 点原始波形（逗号分隔） | 报告页画曲线、人工核对边沿 |
| `S` | 扫 I2C 总线 0x08–0x77，报每个 ACK 地址 | 证明 I2C 外设真在发时钟 |
| 其他 | 原样回显 | 回环测试 |

真机实测：

```
WAVE: 512 点，1–4091（满幅）
I2C:END:0:112          ← 0 ACK / 112 NACK，总线上没从机时的正确结果
```

`docs/report.html` 里那条波形就是这 512 个点画出来的——**不是截图，是数据**。

---

## 多点扫描 + 自动报告页

单点测"1000 Hz/50% → 999/51%"只能证明一次对。评委真正会问的是**换个参数还对吗、范围多宽**，
所以 `scripts/sweep.py` 做两组扫描，每次都是完整链路（生成→编译→烧录→自测→主机解析）：

```bash
python scripts/sweep.py --port COM9
# → docs/sweep.json（原始数据）+ docs/report.html（自包含报告页）
```

真机结果（2026-12-09 23:11）：

**占空比线性度（固定 1 kHz）**

| 设计 | 实测 | 误差 |
|---|---|---|
| 20% | 20% | 0 点 |
| 40% | 41% | 1 点 |
| 60% | 60% | 0 点 |
| 80% | 80% | 0 点 |

**频率精度（固定 50%，跨两个数量级）**

| 设计 | 实测 | 误差 |
|---|---|---|
| 100 Hz | 99 Hz | 1.00% |
| 2 000 Hz | 1 996 Hz | 0.20% |
| 10 000 Hz | 9 997 Hz | 0.03% |

报告页是**工具自己生成的**：自包含 HTML、无 CDN、无外部资源，
带散点图（设计 vs 实测，对角线为完美）与容差徽章，超出容差标黄/红不修饰。
直接可以当演示材料用。

---

## 端到端五步（一条命令全跑）

```
[1] 生成工程   [2] 编译（0 告警）   [3] 烧录（Verification OK）
[4] 自检：PWM/ADC/主频   [5] USART 回环（收方向）
```

| 步 | 证明了什么 |
|---|---|
| 2 编译 | 代码结构正确、外设参数在合法范围 |
| 3 烧录 | 固件能被真实硬件接受（Flash/链接/启动向量） |
| 4 自检 | **跑出来的频率/占空比/主频 = 设计值**（1000 Hz/50% → 999 Hz/51%，sysclk=72MHz） |
| 5 回环 | 发 `PING-12345` 收回 `PING-12345`，**接收方向也通** |

横幅只证明 MCU 能发；自测证明它跑对了；回环证明它听得见。三件事都得有，
少一样就还是"看起来能跑"。

---

## Agent 闭环：一句中文需求 → 决策 → 上板 → 按实测自修正

前面所有流程都是「人给参数，工具照做」。这里把**决策**交给模型：

```
中文需求 → 模型翻成生成器参数 → 生成 → 编译 → 烧录 → 固件自测
                    ↑                                    │
                    └────── 实测不达标就把差异回给它 ←────┘
```

```bash
python scripts/agent_loop.py --需求 "驱动有源蜂鸣器，需要 8 kHz、占空比 15% 的 PWM"
```

真机实测（两次不同需求）：

| 需求 | 模型翻出的参数 | 固件实测 | 判定 |
|---|---|---|---|
| 2.5 kHz / 40% | 2500 Hz / 40% | **2499 Hz / 40%** | ✅ 误差 0.04% |
| 8 kHz / 15%（蜂鸣器） | 8000 Hz / 15% | **7998 Hz / 15%** | ✅ 误差 0.03% |

### 为什么闭环比一次生成有价值

生成器会算错，而且是**不报错地算错**：实测踩过「定时器时钟写死 72 MHz」，
48 MHz 下 2000 Hz 被生成成 1333 Hz。只看"编译通过"永远发现不了，
要等硬件把实测值回来打脸。闭环的意义就在这里——**硬件是最终裁判**。

### 采样参数的两个边界（都是真机撞出来的）

| 场景 | 固定 20 kHz / 512 点的后果 | 现在的做法 |
|---|---|---|
| 10 kHz PWM | 每周期只有 2 个点，边沿检测失效 | 采样率下限取 10×f → 10.3 点/周期，实测 10017 Hz |
| 50 Hz PWM | 512 点只覆盖 1.28 个周期，频率读成 0 | 点数按频率自适应（50 Hz → 4004 点 = 10 周期），实测 49 Hz |

---

# 时钟树：从「要多少 MHz」推出来，不是抄一个 72

原来 `SystemClock_Config()` 是硬编码的 HSE×9 = 72 MHz。对 F103C8 恰好是上限，
所以一直没暴露问题——但这一类的错**不会报错，只会让所有外设整体偏一个倍数**。

现在 `first_light.clock` 会把目标主频推导成 `PLLMUL / AHB / APB1 / APB2 / Flash 等待周期`，
并按数据手册上限检查（SYSCLK ≤ 72、APB1 ≤ 36、APB2 ≤ 72、PLLMUL 2–16）。
做不到就直接抛错，不静默降频。

| 目标 | 推导结果 | Flash 等待 |
|---|---|---|
| 72 MHz | HSE×9，APB1 36 MHz | 2 |
| 48 MHz | HSE×6，APB1 24 MHz | 1 |
| 24 MHz | HSE×3 | 0 |

固件会回报实测主频：`sysclk=48MHz` 是板上 `HAL_RCC_GetHCLKFreq()` 读出来的，
不是抄设计值。

## 自测里挖出的三个"只会让数字偏"的坑

### 1. 采样率是标称值，不是实际值

第一版自测里 `fs` 写成常数 20000。但触发定时器的分频是按 72 MHz 算的，
主频改成 48 MHz 后实际只有 13 337 Hz —— 标称 20 kHz、实际 13.3 kHz 的**假账**。
现在 `fs` 从定时器寄存器实算：

```c
fs = TIMxCLK / ((PSC + 1) * (ARR + 1))
```

### 2. 定时器的时钟被写死 72 MHz

主频改成 48 MHz 后，2 000 Hz 的 PWM 被生成成 1 333 Hz（正好 ×48/72）。
`emit_peripherals` 现在接受 `tim_clk_mhz`，由时钟方案算出
（APB1 分频不为 1 时定时器时钟是 PCLK1 的 2 倍）。

是自测把这个 bug 顶出来的：设计 2 000、实测 1 333，一眼就知道哪里算错了。

### 3. 采样率与 PWM 频率要"扫相位"，光互质不够

- 20 kHz 采 2 kHz（比例正好 10:1）→ 每周期只采到固定 10 个相位，75% 读成 **80%**
- 改成互质的 20 001 Hz → 相位每样本只前进 0.0005 周期，512 点扫过 20% 相位，读成 **70%**
- 改成 `fs = k·f + f/3`（相位步进 1/3 周期）→ 三步扫遍整周期，读成 **76%**（对 75%）

最终精度（真机，72/48 MHz 各测）：

| 设计值 | 实测 | 采样率 |
|---|---|---|
| 1000 Hz / 50% | 999 Hz / 51% | 20 333 Hz |
| 3000 Hz / 25% | 2998 Hz / 23% | 22 004 Hz |
| 2000 Hz / 75%（48 MHz） | 2000 Hz / 76% | 20 671 Hz |

频率误差 < 0.1%，占空比误差 ≤ 2%（ADC 量化级）。

---

# 引脚角色：禁区 → 规则 → 大模型

## 先说一个会让板子锁死的真 bug

原实现判断方向只有一个正则：命中 `LED|EN|CTRL|OUT|SIG|…` 算输出，其余输入。
在真实的四层徽章板上，18 个有网络的 MCU 引脚里**它判对了 0 个**，后果不是难看：

| 引脚 | 网络 | 旧判定 | 真实后果 |
|---|---|---|---|
| PA13 / PA14 | SWDIO / SWCLK | 配成输入 | **SWD 下载口失效，板子锁死** |
| PA11 / PA12 | USB_DM / USB_DP | 配成输入 | USB 无法枚举 |
| OSC_IN / OSC_OUT | — | 输入 / **输出** | 晶振不起振 |
| PB12–PB15 | IMU_CS/SCK/MISO/MOSI | 全配成输入 | SPI 从机不响应 |

现在判定顺序是**安全优先**：

1. **禁区**（确定性，不问模型）：SWD / USB / 振荡器 / BOOT / 电源 / 复位
   → 一律不生成，注释写明原因。这六类判定不经过模型，模型也无法推翻。
2. **规则**（确定性、免费、可测）：`LED/EN/CS/MOSI/SCK` → 输出，
   `KEY/BTN/INT` → 输入（自动上拉），`ADC/POT/SENSE` → 模拟。
3. **大模型**：只处理第 2 步判不出的引脚（通常是中文网络名）。

## 大模型到底做了什么（有数字）

测试集 24 条网络名，中英文各半，判"驱动 / 读取 / 采样"——不涉参数，判定客观：

| 方式 | 正确率 |
|---|---|
| 纯规则 | **9/24 = 37.5%**（9 条英文全对，15 条中文全错） |
| 规则 + 大模型（DeepSeek） | **24/24 = 100%** |

```bash
python scripts/bench_roles.py                     # 37.5%
python scripts/bench_roles.py --provider deepseek # 100%
```

模型只被喂 15 条规则判不出的，**采纳 15/15**，一次调用约 1 秒。
这不是"接了个大模型"，是**只在规则死区里用它**——省钱、可控、可量化。

## 模型挂了会怎样

| 情况 | 行为 |
|---|---|
| 没配 API key | 不调用，直接用规则结果 |
| 超时 / 402 / 网络错 | 捕获，退回规则结果，报告里写明原因 |
| 回复不是合法 JSON | 丢弃，退回规则结果 |
| 回复里角色名不合法 | 丢弃该条，不猜 |
| 想改禁区引脚 | 禁区**根本没进提示词**，无从改起 |

四条都有测试钉住（`tests/test_roles_llm.py`）。

---

# 真实案例 2：四层徽章板（294 器件，含 STM32）

从 `555_blinky` 那个真实四层板工程里用官方 CLI 读出，**不是手工整理的样例**：

```bash
lceda-pro open --path <工程>.eprj3 --headless true          # → sessionId
lceda-pro invoke --session <id> --code-file scripts/read-pins.js
```

| 项 | 数量 |
|---|---|
| 器件 | **294** |
| 引脚（原理图读） | **717** |
| 引脚（网表补网络后） | **693 个带网络名** |
| 网络 | **74** |
| U1（48 脚 STM32F103）可用端口 | 37（其中 18 个有网络） |

自动识别的外设：`USART1/2/3`、`I2C1`、`TIM1–TIM4`、`ADC1(2 通道)`。

## 网络是怎么拿到的

原理图 API 读出的引脚**没有网络名**——网络靠导线/标签表达，不在引脚对象上。
正确路径是**导出 Protel 网表再合并**：

```js
const tabId = await eda.dmt_EditorControl.openDocument(pageUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
const file = await eda.sch_ManufactureData.getNetlistFile('name', 'Protel2');
const text = await file.text();        // 完整 Protel 网表
```

```bash
python scripts/enrich_pins.py     --pins samples/555_badge/pins.json     --netlist samples/555_badge/badge4.net     --out samples/555_badge/pins_with_net.json
# 网表网络数: 693 / 引脚行数: 717 / 命中: 693
```

有了网络，生成器能判方向：

```c
/* PA0/WKUP/ADC0 ← KEY（输入，按网络名判断） */
GPIO_InitStruct.Pin = GPIO_PIN_0;
GPIO_InitStruct.Mode = GPIO_MODE_INPUT;
```

## 踩过的三个坑

| 坑 | 报错 | 正确写法 |
|---|---|---|
| 没激活图页 | `DOCUMENT_NOT_ACTIVE` | 先 `dmt_Schematic.getAllSchematicPagesInfo()` 再 `openDocument(uuid)` |
| 命名空间写错 | `DMT_Schematic is not defined` | `dmt_*` 挂在 **`eda`** 下：`eda.dmt_Schematic` |
| 等价类名猜错 | `Cannot read properties of undefined (reading 'getNetlist')` | 是 `eda.sch_Netlist`（小写），且它返回空串；**用 `sch_ManufactureData.getNetlistFile`** |

样例文件：`samples/555_badge/pins.json`（原始）、`badge4.net`（导出网表）、
`pins_with_net.json`（合并后，生成器实际吃这个）。

---

# 真实案例：听诊器工程（STM32F103C8T6）
python scripts/demo_f103_diag.py
```

输出示例（`samples/f103_diag/pins.json`）：

```
== 识别结果 ==
   USART1(TX+RX) TIM2(CH1) ADC1(1 通道)
   未识别： PC13, VSS, VDD
```

**关键设计：引脚角色要人指定，工具不猜。**

一块板子上 `PA0` 既可以是 TIM2_CH1（PWM 输出），也可以是 ADC1_IN0（模拟输入）。
光看引脚名推不出来，所以有 `roles`：

```python
codegen.emit_peripherals(pins, mcu_name="STM32F103C8Tx",
                         roles={"PA0": "TIM2_CH1", "PA1": "ADC1_IN1",
                                "PA9": "USART1_TX", "PA10": "USART1_RX"},
                         baud=115200, freq=1000, duty=50)
```

- 指定了引脚不支持的功能 → 进 `unknown` 并写明原因，**不会偷偷换一个凑数**
- 不指定（走启发式）→ 生成结果附 `notes`，提示该引脚还有别的用途
- 引脚→功能的对应关系来自 **MCU 功能表**（`src/first_light/mcu/`），来自数据手册，
  不是解析出来的；表里没有的型号**一行代码都不生成**

### 时间参数是算出来的

TIM 的 `PSC/ARR/CCR` 按目标频率实算，不是写死的：

| 目标 | PSC | ARR | CCR | 与手写固件对比 |
|---|---|---|---|---|
| 1000 Hz / 50% | 1 | 35999 | 18000 | ✅ 与听诊器 `MX_TIM2_Init` 完全一致 |
| 3000 Hz / 80% | 0 | 24119 | 19200 | ✅ |

### 编译校验（真编译器，不是「看起来对」）

```bash
export PYTHONPATH=src
python scripts/check_compile_peripherals.py --project E:/MCU/projects/F103_Diag
# 编译通过 · .o 2160 字节 · 零错误
# 告警：无（-Wall -Wextra）
```

用 WSL 里的 `arm-none-eabi-gcc 13.2.1` + 真实 CubeMX HAL 头文件，
`STM32F103xB` / `USE_HAL_DRIVER` 宏齐全，`-c` 编译不链接。

### GPIO 与外设不打架

串口/定时器/ADC 的引脚会被 GPIO 生成器**跳过**：

```c
/* 已由外设初始化接管，此处不重复配置（4 个）：PA0, PA1, PA9, PA10 */
```

否则 `MX_GPIO_Init` 会把 PA9 配成普通输入，调用顺序稍有变化就覆盖掉 `HAL_UART_Init` 的复用配置。

### 与真实固件逐项对照（2026-12-08）

光编过不算数，还得和**已经烧进板子跑通的固件**对一遍。

```bash
python scripts/verify_against_firmware.py --project E:/MCU/projects/F103_Diag
```

做法：把生成代码的符号加 `FL_` 前缀，和手写版编进**同一个 elf**，再用 objdump 比 HAL 调用序列。

```
链接成功（手写版 + 生成版共存于同一个 elf）
    text   23100   data 120   bss 3736

函数                     手写调用  生成调用   结论
MX_TIM2_Init                10       10     一致
MX_ADC1_Init                 8        8     一致
MX_USART1_UART_Init          2        2     一致
MX_I2C1_Init                 2        2     一致
MX_TIM3_Init                 6        6     一致
HAL 调用序列一致：5 个 / 不符 0 个
```

参数对照：

| 函数 | 结果 |
|---|---|
| ADC1 | **完全一致**（55.5 周期采样 / T3_TRGO 触发 / DIV6 时钟 / 自校准） |
| USART1 | **完全一致**（115200 8N1） |
| I2C1 | **完全一致**（100 kHz 7 位地址） |
| TIM2 | 频率相同（1000 Hz），分频选择不同 |
| TIM3 | 频率相同（50 kHz），分频选择不同 |

#### 分频差异是设计取舍，不是错误

| | 手写版 | 生成版 | 结果 |
|---|---|---|---|
| TIM2 1 kHz | PSC=71 / ARR=999 | PSC=1 / ARR=35999 | 都是 1000 Hz |
| TIM3 50 kHz | PSC=71 / ARR=19 | PSC=0 / ARR=1439 | 都是 50000 Hz |
| 占空比分辨率 | 1000 步 | 36000 步 | 生成版高 36 倍 |

**手写版固定 PSC=71 是有原因的**：它的 `PWM_Apply()` 要在运行时改频率和占空比，
固定分频只需改 ARR/CCR，改一次生效一次。生成版追求单点精度，用最小分频换最高分辨率。

两种都对，取舍不同。**这条写进了 README，因为它是真的工程判断，不是参数抄错。**


### 真机闭环：生成代码替换手写固件（2026-12-08 22:45）

编译期等价只是一半。这一版把生成的 5 个外设初始化**真的换进固件、烧进板子**：

```bash
python scripts/make_replaced_firmware.py --project E:/MCU/projects/F103_Diag
# → replaced.hex 61,282 字节
ST-LINK_CLI.exe -c SWD -P replaced.hex -V -Rst
# Verification...OK  Checksum: 0x0020B868
```

| 项 | 指令 | 实测 | |
|---|---|---|---|
| USART1 | `CMD:INFO` | `INFO:PWM=1000/50 BAUD=115200` | ✅ |
| TIM2+ADC 1 kHz | `CMD:PWM:1000:50` | 1000.0 Hz / 51.2% / 摆幅 4095 | ✅ |
| TIM2+ADC 3 kHz | `CMD:PWM:3000:80` | 3000.0 Hz / 79.9% / 摆幅 4091 | ✅ |
| TIM2+ADC 500 Hz | `CMD:PWM:500:25` | 500.0 Hz / 24.4% / 摆幅 4095 | ✅ |
| I2C1 扫描 | `CMD:SCAN` | 112 NACK + `I2C:END` | ✅ |

**5/5 通过，行为与手写版一致。**

#### 第一次烧录是失败的——这个坑值得记住

第一版固件串口全通、命令全 OK，但 `CMD:SAMPLE` 采回来全是 0–16。
根因：生成的 `MX_TIM2_Init` 少了一行 `__HAL_RCC_TIM2_CLK_ENABLE();`，
时钟没开 → 寄存器写入无效 → PWM 无输出 → ADC 采到 0 V。

**编译通过、链接成功、烧录校验 OK、HAL 调用序列与手写版完全一致**——全都发现不了。
只有上板采样才暴露。已固化为回归测试
`test_pwm_timer_opens_its_clock` / `test_trigger_timer_opens_its_clock`。

完整记录见 [docs/验收_生成代码上岗_20261208.md](docs/验收_生成代码上岗_20261208.md)。

### 端到端：生成一个客户端能打开的 .eprj3（原理图 + PCB + 布线）

引脚 → 代码只是半条链。往上走一层，可以生成**完整的 EDA 工程**：
原理图放置与连线、PCB 板框与器件位置、铜线，最后交回客户端打开。

工程生成复用官方 `easyeda-eprj3` 工具链（`build.js --design design.json`），
first-light 负责**把它的产出修成客户端认的格式**——这一步不是可选的，见下。

```bash
# 1. 生成工程（需要同目录另有 easyeda-eprj3 skill 的 node 脚本）
node scripts/build.js --design design.json --dir out/proj

# 2. 合规修复（必做，见下表）
python -c "from first_light.eprj3 import fixup; print(fixup.finalize('out/proj'))"

# 3. 官方校验（不开界面）
python scripts/verify_eprj3.py --dir out/proj

# 4. 客户端真的打开（隐藏窗口）
lceda-pro open --path out/proj/<工程名>.eprj3 --headless true
```

#### 为什么必须做第 2 步

`build.js` 自检报 **0 error、lint 100/100、DRC 100/100**，
但客户端 4.1.123 的 `format validate` 报 **5 个 schema 错误**：

| 文件 | 错误码 | 缺什么 | 修法 |
|---|---|---|---|
| `.epcb2` | SCHEMA_REQUIRED ×5 | PREFERENCE 缺 `preferenceConfig`；PRIMITIVE(DRC/禁止区/板框/分区) 缺 `display` | 补字段，类型来自 `doc format --class-name` |
| `.esch2` | REF_DANGLING ×1 | 图框里的图片 `OBJ` 引用不存在的 BLOB | 清空引用，保留几何 |
| `.esch2` | COMPANION_MISSING ×1 | SCH_PAGE 段缺 CANVAS | 按整段判定后补一行 |

字段类型**不是猜的**，是问客户端问出来的：

```bash
lceda-pro doc format --class-name TPreference   # preferenceConfig: string，必填
lceda-pro doc format --class-name TPrimitive    # display: boolean，必填
```

#### 实测结果（2026-12-08）

```
修复: {"PCB1.epcb2": {"fields": 5, "dangling_blobs": 0, "canvas": 0},
       "P1.esch2":   {"fields": 0, "dangling_blobs": 1, "canvas": 1}}
✓ PCB1.epcb2: error 0 · warning 0 · info 1  (244 条记录)
✓ P1.esch2:   error 0 · warning 0 · info 1  (187 条记录)
全部通过

lceda-pro open --headless → {"sessionId":"1f49b9e7-…","durationMs":4233}
→ 窗口标题变为 ".../ai-resistor-link | 嘉立创EDA(专业版) - V4.1.123"（工程已载入）
```

> 还没做的：**从器件清单自动生成 design.json**（含布局与布线决策）。
> 现在这层由人/AI 写 design.json，本项目的贡献是把「生成→合规→可打开」这条链跑通并钉住。
> 布线与布局的工程判断仍是人的部分，工具链文档也明确要求如此。

## 设计边界（我们不做的事）

- **不做电路设计**：不选型、不生成原理图拓扑、不做 PCB 布局布线
- **不做模拟电路**：运放零漂、偏置匹配、寄生参数、阻抗控制——这些靠生成拼不出来，硬做必然出错
- 只做：从**已经存在的工程**里读出引脚与网络，生成**可编译、可烧录、已验证**的初始化代码

理由：生成式工具最容易死在"看起来对、电气上不行"的地方。把边界画清楚，
用户才知道什么时候能信它、什么时候必须自己上。

> 本项目的可信度来自**可复现的验证**：官方 schema 校验、真实编译器编译、
> 真机烧录后 5/5 串口验收。这些都能由第三方照着脚本复现，不需要相信任何口头宣称。

## 验收表

逐条可复现的验收清单见 **[docs/testcases.md](docs/testcases.md)**：
430 项自动化测试 + 4 项**明确未覆盖**的诚实标注。

```bash
export PYTHONPATH=src
python -m pytest                 # 430 passed（无需装包、无需 PYTHONPATH）
```

## 支持的模型厂商

> **口径：跑通才算，没密钥就写没密钥，不写「开发中」。**
> 依据是**验证记录文件**（`docs/verified/<厂商>.json`），不是手写的表格——
> 赛制说「以提交作品时的验证记录为准」，那就让记录自己说话。

**同一任务** = `T1-gpio-mode`：给模型 4 个 MCU 引脚（引脚名 + 网络名 + 接了什么），
要它判断各自的 GPIO 模式，输出 JSON。**4 项全中才算通过**，判分完全确定。

| 厂商 | 状态 | 模型（版本） | 结果 | 版本来源 |
|---|---|---|---|---|
| **DeepSeek** | ✅ **实测通过** | `deepseek-chat` | **4/4** | 别名，/models 只列 2 个 id |
| **智谱 GLM** | ✅ **实测通过** | `glm-5.3-flash` | **4/4** | 厂商 /models 返回，2026-08-14 |
| **月之暗面 Kimi** | ✅ **实测通过** | `kimi-k3` | **4/4** | 厂商 /models 返回，2026-12-10 |
| **阿里通义** | ✅ **实测通过** | `qwen-flash` | **4/4** | 厂商 /models 返回，2026-08-26 |
| MiniMax | ⚠ **402 余额不足** | `MiniMax-M3.1-Flash` | 鉴权通过，账户没钱 | 未取到（无余额，/models 未验）|
| **百度千帆** | ✅ **实测通过** | `ernie-5.5-flash-preview` | **4/4** | 该厂商未开放 /models，按调用名记录 |
| 讯飞星火 | ⚠ **403 需先充值** | `spark-x2.5` | 未取到（403，端点与模型名已实测）| 需预存余额 |
| **腾讯混元** | ✅ **实测通过** | `hy4-flash` | **4/4** | 厂商 /models 返回，2026-11-16 |
| **火山方舟（豆包）** | ✅ **实测通过** | `doubao-seed-2-1-lite-260915` | **4/4** | 厂商 /models 返回，2026-09-01 |
| **硅基流动（聚合平台）** | 跑通了，**不计入厂商数** | `moonshotai/Kimi-K2.7-Code` | **4/4** | 厂商 /models 返回 |

> **复现命令**（每家一条，只探一家时把 `--provider` 后面换成厂商名）：
> ```bash
> export PYTHONPATH=src
> python scripts/probe_providers.py deepseek
> ```
> **预期结果**：`{"provider": "…", "ok": true, "latency_ms": …}`，四脚判分 **4/4**。
> 每家的完整记录在 `docs/verified/<厂商>.json`，含 `model`、`model_version`、
> `version_source`、`verified_at`、`command`、`expected`、逐脚判分明细。
> 版本信息由 `python scripts/refresh_verified.py` 从厂商 `/models` 拉取——
> **查不到就写"别名不可见"，不编版本号**。

> **关于模型名**：表里每一个模型名都是**当场调用成功过的那个名字**，不是从官网文档抄的。
> 这一点是有代价换来的：`glm-4-flash` 和 `qwen-plus` 都曾在各自账号里下架，
> 照旧名字调用直接 404，而 404 读起来像「这家不支持」。所以现在把模型名当**事实**记录，
> 拿不到真实列表就留 `TBD`——`chat()` 遇到 `TBD` 会当场报错并提示先跑
> `scripts/list_models.py`，而不是发一个注定失败的请求。

> **硅基流动为什么不进「厂商」计数**：它自己不造模型，只代理别家（账号里 92 个模型全是
> DeepSeek / GLM / Kimi / MiniMax 的）。跑通只能证明**适配层通用**，
> 不能算成"又验证了一家厂商"。**能不能计入，寒假问主办方。**

### 厂商数怎么算

```
厂商：DeepSeek + 智谱 + 通义 + Kimi + 百度 + 腾讯 + 字节 = 7 家
聚合平台：硅基流动 —— **不计入**（代理别家模型，只证明适配层通用）
上限：10 家
```

**受阻的：MiniMax（402 余额不足）、讯飞（403 需先充值）**。
没有密钥时，只能通过硅基流动跑它们的模型（如上表的 Kimi-K2.7），但那**不等于该厂商官方 API 已验证**。

**怎么加一家**（代码零改动，只填密钥）：

```bash
# 1. 把密钥写进 .env
echo 'ZHIPU_API_KEY=你的key' >> ~/AppData/Local/hermes/.env

# 2. 跑同一任务，自动落盘验证记录
export PYTHONPATH=src
python benchmarks/t1_gpio_mode.py --provider zhipu

# 3. 看汇总（这张表就是这么来的）
python scripts/vendor_leaderboard.py
```

> **通道如实披露**：注册表里 7 家的 `base_url` 全是厂商**官方域名**（`api.deepseek.com` / `api.moonshot.cn` / `open.bigmodel.cn` / `dashscope.aliyuncs.com` / `qianfan.baidubce.com` / `tokenhub.tencentmaas.com` / `ark.cn-beijing.volces.com`），HTTPS 直连，**没有第三方代理或中转**；聚合平台硅基流动单列、不计入厂商数。

> 「未验证」加一把密钥、跑一次任务就能变「通过」——**不靠写适配代码凑数**。
> 同一厂商只计一次；**聚合平台不计入**（它代理别家模型，跑通只证明适配层通用）。

## 当前状态

- [x] 立项审核通过（2026-12-05）
- [x] 与官方 CLI 打通（`scripts/read-pins.js`，客户端 4.1.123.e61f456f）
- [x] 引脚语义还原（位号 + 引脚号 + 引脚名 + 网络名）
- [x] GPIO 配置生成器
- [x] **厂商适配层：7 家实测 4/4 通过**（+ 硅基流动聚合平台，按官方口径不计入厂商数）
- [x] 验收表与自动化测试（430 项，另有 4 项**明确未覆盖**的诚实标注）
- [x] **生成代码编译验证**（arm-none-eabi-gcc 13.2.1，`-Wall -Wextra` **零告警**，目标文件 968 字节）
- [x] 最小验证固件模板（生成代码替换手写固件，真机 5/5 通过）
- [x] 演示视频（89.5 s，录制时 414 passed；release v0.2.0 附件）
- [x] 提交前公开仓库（已公开：https://github.com/Coisini-duck/first-light ，MIT，2026-12-05 起连续提交）

> 仓库已公开；演示视频已录（89.5 s，见 release v0.2.0 附件；视频奖 1/15 前发布）。

## 参赛信息

- 赛事：嘉立创 EDA AI 驱动硬件开发工具生态热身赛
- 赛道：AI Agent
- 项目：首板点亮：从工程到板子跑起来
- 话题：`#嘉立创EDA CLI API AI硬件开发工具生态热身赛`

## 许可

MIT，见仓库根目录 `LICENSE`。