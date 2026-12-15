# Changelog

## 未发布（main）

- **csrc 第 7 条规则 `CLK_NOT_ENABLED`**：用了外设但整份工程没有 `__HAL_RCC_x_CLK_ENABLE()` → FAIL（真机闭环第一次烧录失败就是缺 `__HAL_RCC_TIM2_CLK_ENABLE`）；整份工程里有 enable 就不报（CubeMX 写在 msp.c 也算）。+4 测试 → 356 passed

## 0.1.0 — 2026-12-15

首个公开版本：从网表/引脚表到固件到上板诊断的闭环。

- **读**：`samples/` 里有 EDA 工程、`.net`、`pins.js` 等样例；`scripts/read-pins.js` 从 EDA 侧导出
- **判**：引脚占用 / 复用冲突 / 时钟 / 容量检查（`first_light.checks`, `clock`, `mcu`）
- **生**：`scripts/emit_project.py` 生成 STM32 HAL 工程并编译，0 告警
- **查**：`scripts/lint_csrc.py` / `first_light.csrc.py` 7 条源码纪律，输出 FAIL / RISK / UNKNOWN
- **测**：`scripts/verify_all.py`（上板 9 项计分卡 + `confirm_board=true`）+ `diagnose.py` 归因
- **接 AI**：`scripts/mcp_server.py`（零依赖手写 JSON-RPC）、`skills/`、`agent/`
- 测试：`python -m pytest` → 356 passed（无需联网、无需 EDA 客户端）
