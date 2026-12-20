# 交付门禁 · DELIVERY_GATE

> 2026-12-20 起生效。写法借鉴 EasyEdaTool（`cc38324/PcbCliTool`）的 CHANGELOG —— 它每个版本都附
> 多平台测试数 + Demo 结果，一张表就让人觉得可靠。本仓库照这个节奏办。

## 四条硬规则

| # | 规则 | 怎么查 | 不过怎么办 |
|---|---|---|---|
| 1 | **测试全绿** | `python -m pytest` → **410 passed**（0 failed）| 不许提交 |
| 2 | **版本带验证表** | `CHANGELOG.md` 该版本下面有「验证表」 | 补上表才能提交 |
| 3 | **真修复** | `python scripts/verify_fix.py --before <旧> --after <新>` → **PASS** | REMAINING / NEW / SUSPECT 都不算修好 |
| 4 | **不编数字** | 表里每个数字都能指回一条命令或一个文件 | 没实测就写「未验证」 |

## 复现命令（离线，不需要 EDA 客户端 / API Key）

```bash
python -m pytest                          # 410 passed
python scripts/demo_f103_diag.py          # 引脚表 → 识别外设 → 生成代码
python scripts/lint_csrc.py --dir <生成目录>  # 8 条源码纪律
python scripts/verify_fix.py --before <旧> --after <新>   # 修复前后语义 Diff
python scripts/demo_fake_fix.py           # 五档假修复演示
```

## 验证表模板（复制这个）

| 验证 | 本次结果 |
|---|---|
| 自动化测试 | `python -m pytest` → N passed |
| CI | GitHub Actions `CI` → success（`<sha>`）|
| 编译 | `arm-none-eabi-gcc -Wall -Wextra` → 0 告警 |
| 真机 | …（没有就写「未上板验证」）|
| 多模型 | … |

## 谁执行

- 每次 commit 前自查 #1、#3
- 每次发版前补齐 #2、#4
- CI：`.github/workflows/ci.yml`（push 自动跑，绿了才算）

## 为什么有这张门禁

`verify_fix` 已经证明过：告警归零 ≠ 修好了（删函数、删代码、塞 `// csrc-ignore` 都能让告警消失）。
同理，测试数字也是——所以表里的每一行都要能当场复现，**不许抄旧表**。
