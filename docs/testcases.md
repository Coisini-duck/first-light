# 验收表 · Testcases

> 每条都要能当场复现。**状态只有两种：通过 / 未覆盖**，没有"基本可用"。
> 全量 18 项自动化测试，一条命令跑完。

```bash
export PYTHONPATH=src
python -m pytest tests -q        # 18 passed
```

---

## 一、输入层 · 能不能从 `.eprj3` 拿到数据

| 编号 | 验收项 | 判定方法 | 对应测试 | 状态 |
|---|---|---|---|---|
| TC-01 | 能连上官方 CLI，且版本 ≥ 4.1.94 | `node scripts/eda.js doctor` 返回 `connected: true` 且 `version` ≥ `minVersion` | 手工（无自动化） | ✅ 本机 4.1.123.e61f456f |
| TC-02 | 能从 `.eprj3` 工程导出引脚表 | `node scripts/pins.js --dir <工程> --json` 有输出且非空 | `test_pins_fixture_exists` | ✅ |
| TC-03 | 导出规模与工程一致 | 555 Blinky：**34 器件 / 107 引脚 / 25 网络** | `test_load_pins_json_counts` | ✅ |
| TC-04 | 同一工程用另一条命令导出，规模互相对得上 | `eda.js netlist` 也是 34 器件 / 25 网络 | `test_real_lceda_netlist`、`test_netlist_json_has_parts_but_no_pin_names` | ✅ |
| TC-05 | 两种 JSON 输出能自动分派 | 首字符 `[` → pins.js；`{` → netlist | `test_load_project_dispatches_by_extension` | ✅ |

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

## 四、明确未覆盖（不隐瞒）

| 项 | 为什么没覆盖 | 影响 |
|---|---|---|
| **CLI 全链路进 CI** | 需要运行中的 EDA 客户端，CI 里起不来 | 导出结果靠一次性手工验证 + 夹具快照兜住 |
| **生成代码未做编译验证** | 环境里没有 `arm-none-eabi-gcc` | 只保证语法结构正确，**没有证明能编译通过** |
| **多页原理图 / 多板工程** | 手上只有单页样本 | 多页时 `pins.js` 会按页返回，逻辑上支持但未实测 |
| **非 STM32 系列** | 只有 STM32 的命名规则被验证 | GD32/CH32 的引脚名写法若有差异，需另加用例 |

## 五、复现步骤（全部手工可走一遍）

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
