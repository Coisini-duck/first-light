# 外部 Agent 实调：Claude Code ↔ first-light MCP · 2026-12-26

> 目的：证明不是「我们自己调自己的函数」——**第三方 Agent 宿主**用 **MCP 协议**（stdio JSON-RPC）真调到了 first-light 的 8 个工具。

## 环境
- **Claude Code `2.1.291`**（模型 `DeepSeek-V4-pro`，经 api.deepseek.com / CC Switch；日志里有一条 `unrecognized_model` 警告，不影响调用）
- first-light 的 MCP server：`scripts/mcp_server.py`（零依赖，stdio JSON-RPC 2.0，8 个工具）

## 接法（一条命令）
```bash
claude mcp add --scope project firstlight -- python scripts/mcp_server.py
# → 写本仓库 .mcp.json: {"mcpServers":{"firstlight":{"type":"stdio","command":"python","args":["scripts/mcp_server.py"]}}}
```
然后：
```bash
printf '%s' "只通过 MCP 工具调用：调 read_pins 读 samples/f103_diag/pins.json，再调 check_design 读同一文件。" \
  | claude -p --allowedTools "mcp__firstlight"
```

## 实调结果（模型原话摘）
> 通过 MCP（stdio JSON-RPC）依次调用了 `initialize` → `read_pins` → `check_design` …
> `read_pins` 读到 **9 个引脚**（1 器件 / 9 网络），但型号**未识别**（网表 PARTTYPE 为空）…
> `check_design` 返回 **0 FAIL / 0 RISK / 1 UNKNOWN**（`PIN_DATA_MISSING`，7 脚名实核对被跳过），整体 `pass=false` …
> summary 原话「无 FAIL 不等于通过：UNKNOWN 是没查得了」

## 踩到的坑（已修，+1 测试）
- **Windows 上管道首行带 UTF-8 BOM**（`\ufeff`）→ 第一条 JSON-RPC 请求 `json.loads` 失败 → 第一个 `read_pins` 被打成「解析失败」。
  修：`scripts/mcp_server.py::serve()` → `line.strip().lstrip("\ufeff")`；测试 `tests/test_mcp_server.py::test_serve_strips_bom_on_first_line`。
- `claude -p --mcp-config <file>` 这个 flag **不存在**（Claude Code 2.1.291 不认）→ 必须用 `claude mcp add --scope project`（写 `.mcp.json`）。

## 试过但没成功的另一路（如实记）
- **Codex CLI `0.160.1`**：`codex exec -c mcp_servers...` → 输出 `ERROR: Reconnecting... waiting for network`（本地 Codex++ 网关 57321 当时没在跑；不是 MCP 的问题，网关起来后可再试）。
