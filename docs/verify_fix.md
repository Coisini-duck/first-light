# verify_fix · 修复前后语义 Diff（`scripts/verify_fix.py`）

> **告警归零 ≠ 电路/代码修好了。** 这个工具回答的是：「告警少了，是真的修了，还是被删/被屏蔽了？」

## 用法

```bash
python scripts/verify_fix.py --before <修前目录或.c> --after <修后目录或.c>
python scripts/verify_fix.py --before out/before --after out/after --json
```

退出码：**0 = PASS**；1 = 其余三档（REMAINING / NEW / SUSPECT）；2 = 参数/路径错误。

## 它怎么做

1. 对修前、修后两棵源码树**各跑一遍 `csrc.lint_files`**（8 条规则）。
2. 按 `(规则码, 目标)` 对齐成三张表：`resolved` / `remaining` / `new`。
3. 另外抓**三种假修复**（任一条出现 → SUSPECT）：
   - `deleted_functions`：修前有的函数在修后**不见了**（删函数=告警自然消失）
   - `files_removed`：少文件
   - `code_lines_dropped`：代码行（非空非注释）**掉 >10%** 且告警有减少
   - `suppression_added`：新增抑制写法（`// csrc-ignore` / `csrc: ignore` / `lint: ignore` / `#if 0`）
4. 四档判定：`NEW`（多出新问题）｜`SUSPECT`（有假修复信号）｜`REMAINING`（还有剩）｜`PASS`（真改完）。

## 四档在说人话

| verdict | 含义 | 例子 |
|---|---|---|
| `PASS` | 问题真改掉了 | 给 ISR 里读的全局补上 `volatile` → `ISR_VAR_NOT_VOLATILE` 消失，代码行没少 |
| `REMAINING` | 改了一部分 | 两个 .c 各有一条，只修好一个 |
| `NEW` | 越修越多 | 补了 volatile，却顺手加了没重定向的 `printf` → `PRINTF_NO_REDIRECT` |
| `SUSPECT` | 假修复 | 把中断函数整个删掉；或者塞一行 `// csrc-ignore` |

## 回归测试

`tests/test_verify_fix.py`（7 例）：真修 PASS｜新问题 NEW｜部分修 REMAINING｜删函数 SUSPECT｜加抑制 SUSPECT｜删代码 SUSPECT｜CLI 退出码 0/1 + JSON 可解析。

## 边界

- 只看 **csrc 的 8 条规则**产出的 finding，不评价引脚表（那是 `checks.py` 的事）。
- `code_lines_dropped` 是启发式（10% 阈值、且只在 `resolved>0` 时判），**大重构**会误报；此时看 `suspects` 里具体数字自己判断。
- 不做跨文件函数体语义比较（不是 AST diff）——判断「改对了没」仍要靠修后的 lint + 上板 `verify_all`。
