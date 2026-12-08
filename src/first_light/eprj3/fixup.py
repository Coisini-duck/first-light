"""eprj3 文件的 schema 合规修复。

背景（2026-12-08）：用第三方 `easyeda-eprj3` 工具链生成的工程，`build.js` 自检
0 error、lint/DRC 100 分，但**官方客户端的 `format validate` 报 6 个 schema 错误**：

| 文件 | 错误码 | 缺什么 |
|---|---|---|
| .epcb2 | SCHEMA_REQUIRED ×5 | PREFERENCE 缺 `preferenceConfig`；PRIMITIVE(DRC/PROHIBITEDREGION/BOARDSHAPE/PARTITION) 缺 `display` |
| .esch2 | REF_DANGLING ×1 | OBJ 引用的图片 BLOB 不存在 |
| .esch2 | COMPANION_MISSING ×1 | SCH_PAGE 缺 CANVAS（warning） |

字段类型不是猜的，是问客户端问出来的：:

    lceda-pro doc format --class-name TPreference   → preferenceConfig: string, 必填
    lceda-pro doc format --class-name TPrimitive    → display: boolean, 必填

修复策略：**只补字段，不重写内容**。每行格式是 ``HEADER||PAYLOAD|`` + LF，
补字段就是在 PAYLOAD 里加一个键，原有键值一律不动。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

# 依据 `lceda-pro doc format --class-name <T>` 的字段表
FIXES = {
    "PRIMITIVE": {"display": True},          # boolean，是否显示
    "PREFERENCE": {"preferenceConfig": ""},  # string，层堆叠偏好来源
}


def _split(line: str) -> Tuple[str, str, str]:
    """拆成 (头部 JSON 串, 载荷 JSON 串, 尾部标记)。"""
    head, sep, rest = line.partition("||")
    if not sep:
        return line, "", ""
    tail = "|" if rest.endswith("|") else ""
    payload = rest[:-1] if tail else rest
    return head, payload, tail


def fix_line(line: str) -> Tuple[str, List[str]]:
    """修复一行；返回 (新行, 补上的字段名列表)。不改动无法解析的行。"""
    if "||" not in line:
        return line, []
    head, payload, tail = _split(line)
    try:
        head_obj = json.loads(head)
        payload_obj = json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return line, []

    if not isinstance(payload_obj, dict) or not isinstance(head_obj, dict):
        return line, []

    wanted: Dict[str, object] = FIXES.get(head_obj.get("type", ""), {})
    added: List[str] = []
    for key, value in wanted.items():
        if key not in payload_obj:
            payload_obj[key] = value
            added.append(key)

    if not added:
        return line, []
    return f"{head}||{json.dumps(payload_obj, ensure_ascii=False, separators=(',', ':'))}{tail}", added


def fix_file(path: str) -> Dict[str, int]:
    """原地修复一个 .epcb2 / .esch2 / .epan2 文件，返回各字段补了几个。"""
    p = Path(path)
    raw = p.read_text(encoding="utf-8")
    lines = raw.split("\n")
    counts: Dict[str, int] = {}
    changed = False
    for i, line in enumerate(lines):
        new, added = fix_line(line)
        if added:
            lines[i] = new
            changed = True
            for k in added:
                counts[k] = counts.get(k, 0) + 1
    if changed:
        # 必须保留 LF：官方格式规定行终止符是 LF，不是 CRLF
        p.write_text("\n".join(lines), encoding="utf-8", newline="")
    return counts


def find_sources(root: str) -> List[str]:
    """找出工程里需要修的文件。"""
    out: List[str] = []
    for ext in ("*.epcb2", "*.esch2", "*.epan2"):
        out.extend(str(x) for x in Path(root).rglob(ext))
    return sorted(out)


def clear_dangling_blobs(path: str) -> int:
    """清掉指向不存在 BLOB 的图片引用，返回改了几处。

    背景：图框符号（A4/A3）里有一个 165×47 的图片对象，引用 ``blob:<sha>``，
    但 BLOB 本体既不在生成的工程里、也不在随库分发的模板里
    （``grep base64 scripts/lib/frame-a4.js`` 为空）。
    官方校验因此报 ``REF_DANGLING``。

    处理方式：**保留几何、清空内容**——把 ``content`` 置空、``fileName`` 清掉，
    图片框位置不变，只是不再引用不存在的图。删掉整条 OBJ 会让
    包裹它的 ``ELE_PLACEHOLDER`` 失去目标，风险更大。
    """
    p = Path(path)
    raw = p.read_text(encoding="utf-8")
    lines = raw.split("\n")

    has_blob_record = any('"type":"BLOB"' in L for L in lines)
    if has_blob_record:
        return 0                      # 有 BLOB 记录就认为引用可解析，不动

    changed = 0
    for i, line in enumerate(lines):
        if '"type":"OBJ"' not in line or '"blob:' not in line:
            continue
        head, payload, tail = _split(line)
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            continue
        obj["content"] = ""
        obj["fileName"] = ""
        lines[i] = f"{head}||{json.dumps(obj, ensure_ascii=False, separators=(',', ':'))}{tail}"
        changed += 1

    if changed:
        p.write_text("\n".join(lines), encoding="utf-8", newline="")
    return changed


# 真实客户端导出（easyeda-eprj3 的 templates/sheet.esch2 第 5 行）抄来的最小 CANVAS。
# 自己拼字段会踩枚举（gridType / layerBrightness 都是 E*Type），所以不猜，直接沿用真机值。
MINIMAL_CANVAS = '{"type":"CANVAS","ticket":1,"id":"CANVAS"}||{"originX":0,"originY":0}|'


# 需要 CANVAS 的文档类型（画布类）。DEVICE 之类的两行小文档不需要，
# 往里面塞 CANVAS 反而可能被判成未知记录。
_CANVAS_DOC_TYPES = {"SCH_PAGE", "PCB", "SYMBOL", "FOOTPRINT"}


def _segments(lines: List[str]):
    """按 DOCHEAD 切分文档段，产出 (docType, 起始行号, 结束行号)。"""
    heads = [i for i, L in enumerate(lines)
             if L.startswith('{"type":"DOCHEAD"') and '"docType"' in L]
    for n, start in enumerate(heads):
        stop = heads[n + 1] if n + 1 < len(heads) else len(lines)
        try:
            doc_type = json.loads(lines[start].split("||")[1].rstrip("|")).get("docType")
        except Exception:
            doc_type = None
        yield doc_type, start, stop


def add_missing_canvas(path: str) -> int:
    """给**整段都没有 CANVAS** 的画布类文档补一行，返回补了几处。

    官方校验对缺 CANVAS 的文档段报 ``COMPANION_MISSING``：
    规范要求 ``DOCHEAD → CANVAS → 其他图元``。缺了编辑器会用缺省画布配置，
    功能不受影响，但校验记一个 warning。

    判定按**整段**扫描，不是只看 DOCHEAD 的下一行——客户端真实导出的模板里
    CANVAS 并不总紧跟在 DOCHEAD 后面，只看下一行会插出重复记录。
    """
    p = Path(path)
    # 必须用 split("\n")：splitlines() 会吞掉文末换行，而规范要求
    # 每条记录以「|」+ LF 结束，少一个换行末条记录就成了不完整记录
    # （官方校验报 DATA_NOT_JSON）。
    lines = p.read_text(encoding="utf-8").split("\n")

    inserts: List[int] = []
    for doc_type, start, stop in _segments(lines):
        if doc_type not in _CANVAS_DOC_TYPES:
            continue
        if any('"type":"CANVAS"' in L for L in lines[start:stop]):
            continue
        inserts.append(start)

    if not inserts:
        return 0

    # 从后往前插，避免前面插入导致行号漂移
    for at in reversed(inserts):
        lines.insert(at + 1, MINIMAL_CANVAS)

    p.write_text("\n".join(lines), encoding="utf-8", newline="")
    return len(inserts)


def finalize(root: str) -> Dict[str, Dict[str, int]]:
    """对一个工程目录跑完整合规修复，返回每个文件改了什么。

    顺序有讲究：先补字段、再清悬空引用、最后补 CANVAS——
    三者互不依赖，但按这个顺序处理的日志读起来最清楚。
    """
    report: Dict[str, Dict[str, int]] = {}
    for f in find_sources(root):
        name = Path(f).name
        report[name] = {
            "fields": sum(fix_file(f).values()),
            "dangling_blobs": clear_dangling_blobs(f),
            "canvas": add_missing_canvas(f),
        }
    return report
