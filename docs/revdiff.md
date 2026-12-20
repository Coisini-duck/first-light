# 改板回归：`revdiff`（两版引脚表逐网络 Diff）

> 改板把 LED 从 PC13 挪到 PB13 —— 原理图改了、固件没跟。
> 能编译、能烧录、能进 main，**灯就是不亮**。
> `revdiff` 拿两版引脚表（`pins.json`）逐网络 diff，把「哪个网络换了脚」当场报出来；
> 退出码 1 可以直接进 CI / pre-commit。

## 用法

```bash
export PYTHONPATH=src

# 两版引脚表对比（有漂移 → 退出码 1；无漂移 → 0）
python scripts/diff_revisions.py --a samples/f103_diag/pins.json \
                                 --b samples/f103_diag_revb/pins.json

# 机器可读
python scripts/diff_revisions.py --a ... --b ... --json

# 顺手按 rev B 重新生成初始化（roles 是引脚角色，不能靠推导）
python scripts/diff_revisions.py --a samples/f103_diag/pins.json \
                                 --b samples/f103_diag_revb/pins.json \
                                 --roles samples/f103_diag_revb/roles.json \
                                 --out out/revb_init.c
```

## 判据（四类结论）

| 情况 | verdict | 退出码 |
|---|---|---|
| 两版一致 | `PASS` | 0 |
| 只有新增网络（加了新器件） | `PASS`（旧接线没动，旧固件照跑） | 0 |
| 有网络换脚（`moved`） | **`DRIFT`** | 1 |
| 有网络被删（`removed`） | **`DRIFT`** | 1 |

## 样例输出（`samples/f103_diag` → `samples/f103_diag_revb`）

```
revdiff：DRIFT — 6 个网络换了脚（改板后旧固件要重生成）
  MOVED    I2C1_SCL       PB6(pin 42) → PB10(pin 21)
  MOVED    I2C1_SDA       PB7(pin 43) → PB11(pin 22)
  MOVED    LED_PC13       PC13(pin 2) → PB13(pin 26)
  MOVED    PWM_OUT        PA0(pin 10) → PA8(pin 29)
  MOVED    UART1_RX       PA10(pin 31) → PA3(pin 13)
  MOVED    UART1_TX       PA9(pin 30) → PA2(pin 12)

  旧固件还写着这些脚：PB6, PB7, PC13, PA0, PA10, PA9
  —— 不改就会「编译通过、引脚按错」；按 rev B 的引脚表重新生成初始化。

  （未变 3 个网络 ｜ 新增 0 ｜ 删除 0）
```

rev B 的 `roles.json` 写的是改板后的角色（PA8→TIM1_CH1、PA2/PA3→USART2、PB10/PB11→I2C2），
`--roles --out` 会生成新的初始化（USART2 / I2C2 / TIM1 / ADC1），可直接替换旧固件里的那一段。

## 怎么比的

- **按网络比**：`net → 该网络上的引脚集合`。引脚号没变、网络换了也算（这是改板常态）。
- 只看有网络名的引脚；**N.C.（net=None）不比**。
- 电源网络（GND / 3V3 …）也参与比较。
- `old_pins()` = moved 的旧脚 + removed 的旧脚：**旧固件还写着的脚**。

## 边界

- 不解析 `.eprj3` 本身 —— 输入是 `pins.json`（官方 CLI 导出）或 `.net` 解析后的引脚表。
- 「旧固件还写着这些脚」只是**提示**，不去猜你固件里哪个宏引用了哪个脚（那是你自己代码的事）。
- 重新生成仍需 `roles.json`：引脚角色（PA0 是 PWM 还是 ADC 输入）**推不出来，必须显式指定**。
- 不比较器件 / 封装 / 坐标 / 网络拓扑（只看网络 ↔ 引脚）。

## 回归测试

`tests/test_revdiff.py`（11 例）：同表无漂移｜rev B 6 moved｜old_pins｜只有新增 PASS｜
删网络 DRIFT｜多脚网络只挪一个也报｜N.C. 忽略｜as_dict 形状｜summarise 文案｜
CLI 退出码 0/1 + JSON｜`--roles --out` 重生成（USART2 / I2C2 / TIM1）。
