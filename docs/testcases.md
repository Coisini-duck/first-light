# 验收表 · Testcases

> 每条都要能当场复现。**状态只有两种：通过 / 未覆盖**，没有"基本可用"。
>
> **计数（2027-01-02 更新）**：验收 **33** 条（✅ 31 · ⏸ 未验证 **2**）· 拒绝路径 **12** 条（全部 ✅）· **未覆盖 5 条**（第六节）· **例外 0 条**（`docs/exceptions.md`）。数字是当场数出来的，不是形容词。
> 全量 430 项自动化测试，一条命令跑完。
> **复核（2027-01-02）**：每行的状态 = **最近一次复核**的结果。最近复核：**Hermes（AI 代跑）｜2027-01-02｜commit bbbc149｜430 collected、exit 0**。
> 照官方 pcb-skill 的规矩：**上次的通过不算** —— 隔天没复跑的行一律视为「待核」；复核人要写真人/AI，不许代签。


```bash
export PYTHONPATH=src
python -m pytest tests -q        # 430 passed
```

> 测试里**不发任何网络请求**：厂商层用 monkeypatch 替掉 `urlopen`，测协议拼接与错误处理。
> 真实连通性由探针脚本单独验证，见第 4 组。

---

## 一、输入层 · 能不能从 `.eprj3` 拿到数据

| 编号 | 验收项 | 判定方法 | 对应测试 | 状态 |
|---|---|---|---|---|
| TC-01 | 能连上官方 CLI，且版本 ≥ 4.1.94 | `node scripts/eda.js doctor` 返回 `connected: true` 且 `version` ≥ `minVersion` | 手工（无自动化） | ✅ 本机 4.1.123.e61f456f |
| TC-02 | 能从 `.eprj3` 工程导出引脚表 | `node scripts/pins.js --dir <工程> --json` 有输出且非空 | `test_pins_fixture_exists` | ✅ |
| TC-03 | 导出规模与工程一致 | 555 Blinky：**34 器件 / 107 引脚 / 25 网络** | `test_load_pins_json_counts` | ✅ |
| TC-04 | 同一工程用另一条命令导出，规模互相对得上 | `eda.js netlist` 也是 34 器件 / 25 网络 | `test_real_lceda_netlist`、`test_netlist_json_has_parts_but_no_pin_names` | ✅ |
| TC-05 | 两种 JSON 输出能自动分派 | 首字符 `[` → pins.js；`{` → netlist | `test_load_project_dispatches_by_extension` | ✅ |
| **TC-33** | **保存 → 重开 → 回读**：改过、保存的工程重新打开读一遍，器件/网络/引脚计数与改前一致（防「写进去了但没落盘」）| 读 `.eprj3` → 再读一次 → 三个计数逐个比 | 待补自动化 | ⏸ 未验证（2027-01-02 加）|

## 二、语义层 · 引脚名与网络对不对

| 编号 | 验收项 | 判定方法 | 对应测试 | 状态 |
|---|---|---|---|---|
| TC-06 | 引脚同时带**引脚名**与**网络名** | `U1.5` → `name=BAT`、`net=BAT_P` | `test_pins_json_carries_semantic_name_and_net` | ✅ |
| TC-07 | 107 个引脚**全部**带引脚名，不残缺 | 计数 `name` 非空的引脚 = 107 | 同上 | ✅ |
| TC-08 | 未连接的引脚**不猜网络**，保留 `None` | 555 板 8 个 NC 引脚 `net is None` | `test_pins_json_nc_pin_is_none` | ✅ |
| TC-09 | `netlist.json` 缺引脚名时不静默通过 | 全部 `semantic_name is None`，器件型号在 | `test_netlist_json_has_parts_but_no_pin_names` | ✅ |
| TC-10 | 两源可合并：型号来自 netlist，名字来自 pins | merge 后 `U1.5` 同时有型号、`BAT`、`BAT_P` | `test_merge_fills_names_into_netlist_project` | ✅ |
| TC-11 | 与 Protel `.net` 解析结果一致（交叉验证） | `.net` 与 `pins.js` 都得 `U1-5 → BAT_P`、34 元件、25 网络 | `test_real_lceda_netlist`、`test_parse_nets_and_pin_names` | ✅ |

## 三、输出层 · 生成的代码对不对

| 编号 | 验收项 | 判定方法 | 对应测试 | 状态 |
|---|---|---|---|---|
| TC-12 | 端口名解析正确 | `PC13→(C,13)`、`PA0/WKUP→(A,0)`、`PA0-WKUP→(A,0)`、`BOOT0→None` | `test_port_pin_parsing` | ✅ |
| TC-13 | 非端口名不会被误判 | 三极管 `G1`/`D1` 不算端口（⚠️ 曾出过这个 bug） | `test_no_mcu_gives_clear_message` | ✅ |
| TC-14 | 能自动找到 MCU，**不依赖器件型号** | `pins.js` 无型号，仍能按引脚名认出 U9 | `test_end_to_end_cli_json_to_gpio_code` | ✅ |
| TC-15 | 端到端：CLI JSON → `MX_GPIO_Init()` | 输出含 `__HAL_RCC_GPIOC_CLK_ENABLE`、`GPIO_PIN_13`、`OUTPUT_PP` | 同上 | ✅ |
| TC-16 | 方向判定可解释 | 网络名含 LED/EN/CTRL/OUT/SIG → 输出，其余输入；判断依据写进注释 | `test_mcu_pins_and_codegen` | ✅ |
| TC-17 | 没有 MCU 的板子**优雅降级**，不抛异常 | 555 板返回空列表 + 一行说明 | `test_555_has_no_mcu_and_codegen_degrades` | ✅ |
| TC-18 | 包结构完整、版本号存在 | 4 个子包可导入 | `test_version`、`test_import_pipeline_modules` | ✅ |

---

## 四、厂商层 · 是不是真的跑通了

| 编号 | 验收项 | 判定方法 | 对应测试 / 命令 | 状态 |
|---|---|---|---|---|
| TC-19 | 厂商注册表结构完整 | 每家都有 `base_url` / `model` / `key_env`，且用 https | `test_registry_shape` | ✅ |
| TC-20 | 「已验证」与「未验证」不重叠、不空口 | 未验证的必须写具体原因 | `test_verified_and_unverified_are_consistent` | ✅ |
| TC-21 | 缺密钥时**明确报出变量名**，不静默失败 | 错误信息含 `DEEPSEEK_API_KEY` | `test_missing_key_raises_with_env_name` | ✅ |
| TC-22 | 请求符合 OpenAI 兼容协议 | URL 以 `/chat/completions` 结尾、Bearer 鉴权、`stream:false` | `test_chat_builds_openai_compatible_request` | ✅ |
| TC-23 | HTTP 错误带上状态码，不吞掉 | 401 出现在异常消息里 | `test_chat_http_error_surfaces_status` | ✅ |
| TC-24 | 响应结构异常时报出原文片段 | 含「结构异常」 | `test_chat_bad_payload_raises` | ✅ |
| TC-25 | 探针失败不抛异常，只回报 | `ok:false` + 原因 | `test_probe_reports_failure_without_raising` | ✅ |
| TC-26 | 没有密钥的厂商不发请求 | 全部返回「缺密钥」 | `test_probe_all_skips_vendors_without_keys` | ✅ |
| TC-27 | **真实连通**：DeepSeek 调得通 | `python scripts/probe_providers.py deepseek` 返回 `ok:true` | 手工实测 | ✅ **909 ms，回复「收到」** |
| TC-28 | 其余五家 | 缺密钥，未发请求 | 手工 | ⏸ 未验证 |

### 这一组的口径

赛事规则说兼容性加分按「同一任务**实测通过**的厂商数」计，同一厂商只计一次。
所以表里不能写"已支持 Kimi"——**没有密钥就是没有跑通**。
加一个密钥、跑一次探针，`未验证` 才会变成 `通过`，**不靠写适配代码凑数**。

---

## 五、编译层 · 生成的代码真能编过吗

| 编号 | 验收项 | 判定方法 | 证据 | 状态 |
|---|---|---|---|---|
| TC-29 | 生成的 `MX_GPIO_Init()` 能通过 ARM 编译器 | `python scripts/check_compile.py` 退出码 0 | arm-none-eabi-gcc **13.2.1**，`-mcpu=cortex-m3 -mthumb -std=c11` | ✅ |
| TC-30 | 在真实 HAL 头文件下编译，不是桩 | 用 CubeMX 工程的 `Drivers/` + `Core/Inc` | `F103_LED` 工程的 HAL 与 CMSIS | ✅ |
| TC-31 | 零告警 | 开启 `-Wall -Wextra` 后 gcc 输出为空 | 输出区完全为空 | ✅ |
| TC-32 | 产出真实目标文件 | `.o` 非空 | **968 字节** | ✅ |

> **口径：只做了 `-c` 编译，未链接、未烧录。** 它证明的是"生成的代码是合法且类型正确的 C"，
> 不是"这份配置在你的板子上跑得起来"。后者需要真板子。

复现（工具链在 WSL Ubuntu-24.04 里，`apt install gcc-arm-none-eabi`）：

```bash
wsl -d Ubuntu-24.04 -- bash -lc \
  "cd '<仓库>' && PYTHONPATH=<仓库>/src python3 scripts/check_compile.py \
   --hal /mnt/e/MCU/projects/F103_LED"
```

---

## 六、明确未覆盖（不隐瞒）

| 项 | 为什么没覆盖 | 影响 |
|---|---|---|
| **CLI 全链路进 CI** | 需要运行中的 EDA 客户端，CI 里起不来 | 导出结果靠一次性手工验证 + 夹具快照兜住 |
| **链接 / 烧录 / 真板（进不了 CI）** | CI 没有工具链与板子 —— 这层只在本地手工跑（`verify_all.py` 计分卡 **9/9**，12-20 复验；F4 只到**编译**，`verify_all --mcu STM32F401CC` 生成+编译已过）| CI 抓不到链接期 / 上电后的错 |
| **多页原理图** | ✅ **真实两页 `.eprj3` 已验**（`samples/two_page_f103/` + `tests/test_multipage_real.py` 4 项，12-20）：52 行导出全进、`MID` 跨页合并、37 个 GPIO 认出、checks 0 条、codegen 覆盖 `GPIO_PIN_13/0/1/9/6`；合成表 4 项保留（`tests/test_multipage.py`）| **多板（位号重名）仍不支持**，但现在 `checks` 会报 `MULTI_BOARD`（12-20：≥2 个位号各 ≥3 个端口脚，或同一位号同脚号不同引脚名）|
| **F4 代码生成** | ✅ 已适配并编译（12-20）：AF 号表 `mcu/f401cc_af.py`（46 条，STM32duino 生成自 CubeMX DB 6.0.180）→ `GPIO_InitStruct.Alternate = GPIO_AFx_<inst>`；F4 时钟 `clock_f4.plan_f4` → PLLM=25/N=336/P=4/Q=7 → 84 MHz；F4 HAL 模块 / startup / it 文件名；`arm-none-eabi-gcc -Wall -Wextra` 生成代码 0 告警，app.elf text **58,288 B**；带 ADC 自测的 F4 工程也编过（text **64,316 B**）；`verify_all.py --mcu STM32F401CC` 走 F4 分支（生成+编译已过）| **12-26 首次上板：3/9**（生成✅ 编译 0 告警 181,318 B✅ 烧录 verify✅ / 串口 0 字节待接线） |
| **非 STM32 系列** | 只有 STM32 的命名规则被验证 | GD32/CH32 的引脚名写法若有差异，需另加用例 |

## 七、复现步骤（全部手工可走一遍）

```bash
# 1. 起桥（隐藏到托盘，不弹窗）
"E:\lceda-pro\lceda-pro.exe" --owner
node scripts/eda.js doctor                     # 期望 connected: true

# 2. 从 .eprj3 导出两种 JSON
node scripts/pins.js   --dir "<工程目录>" --json > pins.json
node scripts/eda.js    netlist --dir "<工程目录>" --out netlist.json

# 3. 生成 GPIO 代码
export PYTHONPATH=src
python -c "
from first_light.parser import load_project
from first_light import pinmap, codegen
prj  = load_project('pins.json')
pins = pinmap.mcu_pins(prj)
print(codegen.emit_gpio_init(pins))
"
```


---

## 八、拒绝路径 · 拦下来 = 通过（2026-12-29 补）

> 这一组的**通过标志是「被拒」**，不是「拿到结果」。
> 如果有人把某条拒绝改成静默通过（`except: pass` / 悄悄兜底 / 悄悄 clamp），下表每一行都会红。
> 对应测试全在 `python -m pytest` 的 430 项里。

| 编号 | 场景 | 必须发生什么 | 钉住它的测试 / 证据 | 状态 |
|---|---|---|---|---|
| RC-01 | 板子里**没有 MCU**（555 Blinky）| 返回空 + 一行说明，**不抛异常** | `test_555_has_no_mcu_and_codegen_degrades` | ✅ |
| RC-02 | 目标是 **CH32**（RISC-V）| 直接硬拦截，note 写明 `CH32V203` / `RISC-V` | `test_detect_target_ch32_is_hard_block` | ✅ |
| RC-03 | 别的 F4 型号（不是 F401CC）| 拒绝并给原因，不猜 | `test_other_f4_models_still_refused_with_reason` | ✅ |
| RC-04 | 不支持的型号 | 有原因可查、且不在支持名单里 | `test_unsupported_models_have_reasons`、`test_supported_model_not_in_unsupported` | ✅ |
| RC-05 | 多板（2 颗 MCU / 同槽位不同引脚名）| 报 `MULTI_BOARD`，**不猜用哪颗** | `test_multi_board_two_mcus_flagged`、`test_multi_board_same_slot_different_pin_names_flagged` | ✅ |
| RC-06 | 封装对不上：**真实** F407 板（507 脚）、F103ZET6 板（355 脚）| `SystemExit` 拒绝（`封装配不上：77 条` / `75 条`）| `test_package_problems_block_generation` + `docs/REAL_BOARDS.md` 板 3 / 板 4 | ✅ |
| RC-07 | 假修复：**删 ISR** / **加抑制注释** / **代码缩水** | `verdict=SUSPECT`，退出码 1（不是 PASS）| `test_deleting_the_isr_is_suspect_not_pass`、`test_suppression_comment_is_suspect`、`test_shrinking_code_without_deleting_functions_is_suspect` | ✅ |
| RC-08 | 不可能的时钟（超出 PLL 范围）| 拒绝，**不悄悄 clamp 到边界** | `test_impossible_clock_is_rejected_not_silently_clamped` | ✅ |
| RC-09 | 厂商缺 API Key | 报出**环境变量名**（`DEEPSEEK_API_KEY`），不静默失败 | `test_missing_key_raises_with_env_name` | ✅ |
| RC-10 | 没经人确认就调 `verify` / 模型基准 | 工具层拒绝（需 `confirm_*`）| `test_verify_refuses_without_human_confirmation`、`test_bench_model_call_refused_without_human_consent` | ✅ |
| RC-11 | `install_skill` 不加 `--force` 且已存在 | 拒绝覆盖 | `test_refuses_to_overwrite_without_force` | ✅ |
| RC-12 | ESP-IDF：flash 引脚出现在要配的列表里 | 跳过并 block（不瞎配）| `test_flash_pin_is_skipped_and_blocks` | ✅ |

**一句话**：`docs/evidence/SHA256SUMS` 管「文件没被改」，这一节管「该拒的真的拒了」。
