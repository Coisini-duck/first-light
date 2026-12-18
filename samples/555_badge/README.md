# 真实案例 2：555 徽章板（四层板，含 STM32）

## 这个案例怎么来的

数据是用**官方 CLI 从真实工程里读出来的**，不是手工整理的：

```bash
lceda-pro open --path <工程>.eprj3 --headless true        # → sessionId
lceda-pro invoke --session <id> --code-file scripts/read-pins.js
```

源工程：`workspace\嘉立创赛\555_blinky\samples\badge4\prompt-badge-4layer.eprj3`
（四层板，带 USB、CH340、STM32F103 主控、若干外围）

## 读到什么

| 项 | 数量 |
|---|---|
| 器件 | **294** |
| 引脚 | **717** |
| 带网络名的引脚 | **0** |
| 识别到的 MCU（U1，48 脚） | 37 个可用端口引脚 |

U1 的引脚名是标准 STM32 风格：`PC13/TAMPER_RTC`、`PA0/WKUP/ADC0`、`PA9/USART1_TX`……

## 两个发现

### 1. `pin.net` 在这类工程上是空的

引脚只给了 `name / x / y`，**没有网络名**。原因是这些工程的网络是靠**导线连通性**推出来的，
不存在引脚对象上。

**影响**：
- 我们无法从单引脚读出"这个脚接的是什么网络"
- 但 **`emit_peripherals()` 不依赖网络名**——它靠引脚名查 MCU 功能表，照样推出了 USART1

**下一步**：网络要从导线几何推（`eda.sch_PrimitiveWire.getAll()` +
引脚坐标与导线端点匹配），这是待做项。

### 2. 修掉一个真 bug：必须先激活图页

`scripts/read-pins.js` 原来直接调 `eda.sch_PrimitiveComponent.getAll()`，
在**刚 open 的工程**上必然失败：

```
EXECUTION_ERROR: 获取所有器件失败。请先调用 dmt_EditorControl.openDocument(<图页 uuid>)
```

正确写法（已验证）：

```js
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
await eda.dmt_EditorControl.openDocument(pages[0].uuid);   // ← 这一步不能少
const comps = await eda.sch_PrimitiveComponent.getAll();
```

注意 **`dmt_*` 挂在 `eda` 命名空间下**，不是全局变量——
写成全局 `DMT_Schematic` 会 `ReferenceError: DMT_Schematic is not defined`。

## 怎么跑

```bash
export PYTHONPATH=src
python -c "
from first_light.parser import load_pins_json
from first_light import pinmap, codegen
prj = load_pins_json('samples/555_badge/pins.json')
print('器件', len(prj.parts), '引脚', len(prj.pins))
print('MCU 引脚', len(pinmap.mcu_pins(prj)))
print(codegen.emit_peripherals(prj.pins)[:300])
"
```

实测输出：

```
器件 294 引脚 717
MCU 引脚 37
/* 由 first-light 生成的**外设初始化** · 目标 STM32F103C8Tx */
UART_HandleTypeDef huart1;
static void MX_USART1_UART_Init(void)
...
```

## 这个案例证明了什么

1. **通用性**：不是只有听诊器那一块板能跑——294 器件、四层板的真实工程同样能解析并生成代码
2. **对缺失数据有降级**：没有网络名时不报错，靠引脚名照样识别外设
3. **CLI 链路可复现**：任何人拿着同一个工程，跑同一串命令能拿到同样的输出
