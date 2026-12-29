# 案例 02 · 假修复拦截：告警归零 ≠ 修好了

`verify_fix.py` 对「修前 / 修后」两棵树做语义 Diff，给四种结论：

| verdict | 含义 |
|---|---|
| `PASS` | 问题真改掉了（resolved，无 new、无假修复信号）|
| `REMAINING` | 还有剩余问题 |
| `NEW` | 修出了新问题 |
| `SUSPECT` | **告警少了，但是靠删函数 / 删代码 / 加抑制注释换来的 → 不算修好** |

## 运行

```bash
export PYTHONPATH=src
python scripts/demo_fake_fix.py
```

## 预期结果（实测，退出码 0）

```
✅ A 真修(补 volatile)         → PASS      (期望 PASS)  resolved=1 new=0
✅ B 删掉中断函数                 → SUSPECT   (期望 SUSPECT)  [... deleted_functions ... code_lines_dropped ...]
✅ C 加抑制注释                  → SUSPECT   (期望 SUSPECT)  [... suppression_added ...]
✅ D 修出新问题(printf)          → NEW       (期望 NEW)  resolved=1 new=1
✅ E 只修一半                   → REMAINING (期望 REMAINING)  remaining=1

判据：A=PASS；B/C=SUSPECT；D=NEW；E=REMAINING。告警归零 ≠ 修好了。
```

完整输出（含 5 条 ✅ 后再次跑 verify_fix 的 REMAINING 定位）：`expected_output.txt`（1,101 字节）
