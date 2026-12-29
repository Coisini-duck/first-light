# examples · 三个可离线复跑的案例

> 对应 README「快速开始 → 三个可运行案例」。**全部不需要 EDA 客户端 / 硬件 / API Key / 联网。**
> 每个案例一个文件夹：`prompt.md`（任务原话）+ `README.md`（命令 / 预期）+ `expected_output.txt`（实跑输出快照）。

| 案例 | 你让它做哪件事 | 命令 | 退出码 |
|---|---|---|---|
| [case-01-f103-diag](case-01-f103-diag/) | 读引脚表 → 识别外设 → 生成 `MX_GPIO_Init` | `python scripts/demo_f103_diag.py` | 0 |
| [case-02-fake-fix](case-02-fake-fix/) | 假修复拦截：PASS / SUSPECT / NEW / REMAINING 五连 | `python scripts/demo_fake_fix.py` | 0 |
| [case-03-regress](case-03-regress/) | 全样本回归：6 样本，其中 1 个**按设计拦截** | `python scripts/regress.py` | 0 |

## 环境（三条命令）

```bash
git clone https://github.com/Coisini-duck/first-light.git && cd first-light
pip install -r requirements.txt
export PYTHONPATH=src        # Windows: set PYTHONPATH=src
```

- 这三个案例只用到 Python 3.10+ 标准库（requirements 里装的是测试用的 pytest）。
- `expected_output.txt` 是 **2026-12-29 在本机实跑的原文**；数字若变，以运行输出为准。
- 完整像素级证据（真机 9/9 计分卡 / 上板报告 / 证据哈希）见 `../docs/report.html`、`../docs/evidence/SHA256SUMS`。
