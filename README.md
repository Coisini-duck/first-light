# 首板点亮 · First Light

> 从嘉立创 EDA 工程到板子跑起来
> 参赛话题：`#嘉立创EDA CLI API AI硬件开发工具生态热身赛`

---

## 这是什么

PCB 打样寄到了，板上电，灯不亮。

问题往往不在焊接，而在于——**没人知道这颗 MCU 的哪些引脚该配成什么模式**。

`first-light` 通过嘉立创 EDA 官方 CLI 读取 `.eprj3` 工程，还原出「器件 → 引脚 → 网络」的真实连接关系，
生成 MCU 的 GPIO 初始化配置和一份上电自检清单，让板子第一次上电时就能看见自己活着。

它不是画板工具，不是审图工具，也不生成硬件描述语言。
它只解决一件事：**把已经做出来的板子，先跑起来。**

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

## 快速开始

```bash
# 1. 起桥（隐藏到托盘，不弹全窗）
"E:\lceda-pro\lceda-pro.exe" --owner
node scripts/eda.js doctor            # 期望 connected: true

# 2. 从 .eprj3 导出引脚表
node scripts/pins.js --dir "<工程目录>" --json > pins.json

# 3. 生成 GPIO 配置
export PYTHONPATH=src
python -c "
from first_light.parser import load_project
from first_light import pinmap, codegen
prj  = load_project('pins.json')
print(codegen.emit_gpio_init(pinmap.mcu_pins(prj)))
"
```

## 三个可运行案例

官方要求仓库至少含 3 个可运行测试案例，并写明安装步骤、运行命令与预期结果。

**安装**（Python 3.9+，无第三方运行时依赖；测试需要 pytest）：

```bash
git clone https://github.com/Coisini-duck/first-light.git
cd first-light
pip install -r requirements.txt
export PYTHONPATH=src        # Windows: set PYTHONPATH=src
```

| # | 案例 | 运行命令 | 预期结果 |
|---|---|---|---|
| 1 | **网表解析**：读 `.net` / `pins.json`，筛出 MCU 引脚 | `python -m pytest tests/test_netlist.py -q` | `7 passed` —— 解析真实 555 工程得到 34 个器件、107 个引脚 |
| 2 | **引脚映射与代码生成**：器件引脚 → GPIO 模式 → HAL 初始化代码 | `python -m pytest tests/test_cli_pins.py -q` | `9 passed` —— 生成的 `MX_GPIO_Init` 可直接编译 |
| 3 | **厂商适配与标准任务**：同一任务打多家模型，按回执判定 | `python -m pytest tests/test_benchmark.py tests/test_agent.py -q` | `30 passed` —— 含 T1 任务的 4/4 判定与错误重试 |

全量回归：`python -m pytest tests -q` → `48 passed`。

> 案例 1、2 不需要网络和密钥；案例 3 里的适配层测试全部用 monkeypatch，也不发真实请求。
> 真正打网络的是 `scripts/probe_providers.py`，没有密钥时它会写「缺密钥」而不是「开发中」。

## 验收表

逐条可复现的验收清单见 **[docs/testcases.md](docs/testcases.md)**：
48 项自动化测试 + 4 项**明确未覆盖**的诚实标注。

```bash
export PYTHONPATH=src
python -m pytest tests -q        # 48 passed
```

## 支持的模型厂商

> **口径：跑通才算，没密钥就写没密钥，不写「开发中」。**
> 依据是**验证记录文件**（`docs/verified/<厂商>.json`），不是手写的表格——
> 赛制说「以提交作品时的验证记录为准」，那就让记录自己说话。

**同一任务** = `T1-gpio-mode`：给模型 4 个 MCU 引脚（引脚名 + 网络名 + 接了什么），
要它判断各自的 GPIO 模式，输出 JSON。**4 项全中才算通过**，判分完全确定。

| 厂商 | 状态 | 模型 | 结果 |
|---|---|---|---|
| **DeepSeek** | ✅ **实测通过** | `deepseek-chat` | **4/4** |
| **智谱 GLM** | ✅ **实测通过** | `glm-5.3-flash` | **4/4** |
| **月之暗面 Kimi** | ✅ **实测通过** | `kimi-k3` | **4/4** |
| **阿里通义** | ✅ **实测通过** | `qwen-flash` | **4/4** |
| MiniMax | ⚠ **402 余额不足** | `MiniMax-M3.1-Flash` | 鉴权通过，账户没钱 |
| **百度千帆** | ✅ **实测通过** | `ernie-5.5-flash-preview` | **4/4** |
| 讯飞星火 | ⚠ **403 需先充值** | `spark-x2.5`（端点与模型名已实测） | 开通后付费要预存余额 |
| **腾讯混元** | ✅ **实测通过** | `hy4-flash`（TokenHub） | **4/4** |
| **火山方舟（豆包）** | ✅ **实测通过** | `doubao-seed-2-1-lite-260915` | **4/4** |
| 硅基流动（聚合平台） | 跑通了，**不计入厂商数** | `moonshotai/Kimi-K2.7-Code` | 4/4 |

> **为什么有五家写着 `TBD` 而不是随便填个模型名**：`glm-4-flash` 和 `qwen-plus` 都曾经
> 在各自账号里下架，照旧名字调用直接 404，而 404 读起来像"这家不支持"。
> 所以拿不到真实模型列表之前，宁可写 `TBD` —— `chat()` 遇到 `TBD` 会当场报错并提示
> 先跑 `scripts/list_models.py`，而不是发一个注定失败的请求。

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

> 「未验证」加一把密钥、跑一次任务就能变「通过」——**不靠写适配代码凑数**。
> 同一厂商只计一次；**聚合平台不计入**（它代理别家模型，跑通只证明适配层通用）。

## 当前状态

- [x] 立项审核通过（2026-12-05）
- [x] 与官方 CLI 打通（`pins.js` / `eda.js netlist`）
- [x] 引脚语义还原（位号 + 引脚号 + 引脚名 + 网络名）
- [x] GPIO 配置生成器
- [x] 厂商适配层（DeepSeek **实测通过**，其余待密钥）
- [x] 验收表与自动化测试（28 项）
- [x] **生成代码编译验证**（arm-none-eabi-gcc 13.2.1，`-Wall -Wextra` **零告警**，目标文件 968 字节）
- [ ] 最小验证固件模板
- [ ] 多厂商适配与验证记录
- [ ] 演示视频

> 开发期在寒假集中推进，仓库暂为私有，提交时转为公开。

## 参赛信息

- 赛事：嘉立创 EDA AI 驱动硬件开发工具生态热身赛
- 赛道：AI Agent
- 项目：首板点亮：从工程到板子跑起来
- 话题：`#嘉立创EDA CLI API AI硬件开发工具生态热身赛`

## 许可

待定（提交前补 LICENSE）。
