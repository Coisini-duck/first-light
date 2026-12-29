# docs/evidence/ · 证据哈希清单

`SHA256SUMS` 给 `docs/` 里**可复核的证据文件**逐文件算 SHA256（`sha256sum` 格式，LF 换行）：

| 文件 | 数 |
|---|---|
| `docs/*.json`（sweep / bench / cross_model / regress / traps）| 6 |
| `docs/verified/*.json`（7 家厂商实测记录）| 8 |
| `docs/report.html`、`docs/evidence.html`（自包含报告页）| 2 |
| **合计** | **16** |

## 生成 / 校验

```bash
python scripts/make_evidence_sums.py           # 重算并写清单
python scripts/make_evidence_sums.py --verify  # 只核对：不一致 → 打印 CHANGED/NEW/GONE，退出码 1
sha256sum -c docs/evidence/SHA256SUMS          # 等价的手工命令（Git Bash / WSL 可用）
```

## 口径

- **只收数据和报告**（json + 两个 html），不收 markdown 文档——那种本来就会改。
- **改了任何被覆盖的 file → 必须重跑** `make_evidence_sums.py`；不重跑 `--verify` 就红。
- 清单覆盖的是「证据文件」本身，不证明实验做对了——数字对不对要回到 `docs/testcases.md` / `docs/REPORT` 里逐条复现。
- 为什么有这一页：评审不必相信我们的话，**一个哈希就能确认「这份报告和这份数据是同一份文件」**。
