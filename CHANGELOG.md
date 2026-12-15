# Changelog

## 0.1.0 — 2026-12-15

首个公开版本：从网表/引脚表到固件到上板诊断的闭环。

- **读**：`samples/` 里有 EDA 工程、`.net`、`pins.js` 等样例；`scripts/read-pins.js` 从 EDA 侧导出
- **判**：引脚占用 / 复用冲突 / 时钟 / 容量检查（`first_light.checks`, `clock`, `mcu`）
- **生**：`scripts/emit_project.py` 生成 STM32 HAL 工程并编译，0 告警
- **查**：`scripts/lint_csrc.py` / `first_light.csrc.py` 6 条源码纪律，输出 FAIL / RISK / UNKNOWN
- **测**：`scripts/verify_all.py`（上板 9 项计分卡 + `confirm_board=true`）+ `diagnose.py` 归因
- **接 AI**：`scripts/mcp_server.py`（零依赖手写 JSON-RPC）、`skills/`、`agent/`
- 测试：`python -m pytest` → 352 passed（无需联网、无需 EDA 客户端）
