"""eprj3 schema 合规修复测试（2026-12-08）。

这些契约是拿官方 `lceda-pro format validate` 反推出来的：
`easyeda-eprj3` 的 build.js 自检 0 error，客户端却报 5 个必填字段缺失 + 悬空引用。
补字段的类型全部来自 `lceda-pro doc format --class-name <T>`，不是猜的。
"""
from __future__ import annotations

import json

from first_light.eprj3 import fixup

HEAD = '"type":"PRIMITIVE","ticket":138,"id":"[\\"PRIMITIVE\\",\\"DRC\\",0]"'
PREF = '"type":"PREFERENCE","ticket":133,"id":"PREFERENCE"'


def _payload(line: str) -> dict:
    return json.loads(line.split("||", 1)[1].rstrip("|"))


# ── 补字段 ───────────────────────────────────────────────────────────────

def test_primitive_gets_display():
    line = '{' + HEAD + '}||{"color":"#FFCC00"}|'
    new, added = fixup.fix_line(line)
    assert added == ["display"]
    assert _payload(new)["display"] is True
    assert _payload(new)["color"] == "#FFCC00"        # 原有字段不动
    assert new.endswith("|")


def test_preference_gets_config():
    line = '{' + PREF + '}||{"snap":true}|'
    new, added = fixup.fix_line(line)
    assert added == ["preferenceConfig"]
    assert _payload(new)["preferenceConfig"] == ""
    assert _payload(new)["snap"] is True


def test_existing_field_not_overwritten():
    line = '{' + HEAD + '}||{"display":false}|'
    new, added = fixup.fix_line(line)
    assert added == []
    assert _payload(new)["display"] is False


def test_unknown_type_untouched():
    line = '{"type":"NET","ticket":5,"id":"[\\"NET\\",\\"GND\\"]"}||{"name":"GND"}|'
    new, added = fixup.fix_line(line)
    assert added == []
    assert new == line


def test_tombstone_untouched():
    """空载荷墓碑（删除标记）不能动，动了就丢删除信息。"""
    line = '{"type":"ATTR","ticket":19,"id":"5e1acae23546c1b3"}|||'
    new, added = fixup.fix_line(line)
    assert added == []
    assert new == line


def test_malformed_line_untouched():
    line = "not a record at all"
    new, added = fixup.fix_line(line)
    assert added == [] and new == line


# ── 悬空 BLOB ────────────────────────────────────────────────────────────

def test_blob_reference_cleared_when_no_blob_record(tmp_path):
    p = tmp_path / "a.esch2"
    obj = ('{"type":"OBJ","ticket":61,"id":"e727"}||'
           '{"startX":484,"fileName":"","content":"blob:abc123"}|')
    p.write_text('{"type":"DOCHEAD"}||{"docType":"SYMBOL"}|\n' + obj + "\n",
                 encoding="utf-8", newline="")
    assert fixup.clear_dangling_blobs(str(p)) == 1
    saved = p.read_text(encoding="utf-8")
    assert "blob:abc123" not in saved
    assert '"startX":484' in saved            # 几何保留


def test_blob_reference_kept_when_blob_record_exists(tmp_path):
    p = tmp_path / "a.esch2"
    lines = [
        '{"type":"DOCHEAD"}||{"docType":"SYMBOL"}|',
        '{"type":"BLOB","ticket":1,"id":"abc123"}||{"data":"..."}|',
        '{"type":"OBJ","ticket":61,"id":"e727"}||{"content":"blob:abc123"}|',
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    assert fixup.clear_dangling_blobs(str(p)) == 0
    assert "blob:abc123" in p.read_text(encoding="utf-8")


# ── CANVAS ──────────────────────────────────────────────────────────────

def test_canvas_added_to_bare_sch_page(tmp_path):
    p = tmp_path / "b.esch2"
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SYMBOL","uuid":"s1"}|',
        '{"type":"CANVAS","ticket":1,"id":"CANVAS"}||{"originX":0,"originY":0}|',
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"p1"}|',
        '{"type":"META","ticket":1,"id":"META"}||{"title":"P1"}|',
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    assert fixup.add_missing_canvas(str(p)) == 1
    out = p.read_text(encoding="utf-8")
    assert out.count('"type":"CANVAS"') == 2


def test_canvas_not_duplicated_when_present_later(tmp_path):
    """CANVAS 不在 DOCHEAD 下一行时也不能再插一条。"""
    p = tmp_path / "c.esch2"
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"p1"}|',
        '{"type":"META","ticket":1,"id":"META"}||{"title":"P1"}|',
        '{"type":"CANVAS","ticket":1,"id":"CANVAS"}||{"originX":0,"originY":0}|',
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    assert fixup.add_missing_canvas(str(p)) == 0


def test_canvas_skips_device_docs(tmp_path):
    p = tmp_path / "d.esch2"
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"DEVICE","uuid":"d1"}|',
        '{"type":"ATTR","ticket":1,"id":"x"}||{"x":1}|',
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    assert fixup.add_missing_canvas(str(p)) == 0


def test_trailing_newline_preserved(tmp_path):
    """规范要求每条记录以「|」+ LF 结束，少一个换行官方校验报 DATA_NOT_JSON。"""
    p = tmp_path / "e.esch2"
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"p1"}|',
        '{"type":"META","ticket":1,"id":"META"}||{"title":"P1"}|',
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    fixup.add_missing_canvas(str(p))
    assert p.read_text(encoding="utf-8").endswith("\n")


# ── 汇总 ────────────────────────────────────────────────────────────────

def test_finalize_reports_per_file(tmp_path):
    d = tmp_path / "proj"
    (d / "pcb").mkdir(parents=True)
    pcb = d / "pcb" / "PCB1.epcb2"
    pcb.write_text(
        '{"type":"PREFERENCE","ticket":133,"id":"PREFERENCE"}||{"snap":true}|\n', encoding="utf-8")
    rep = fixup.finalize(str(d))
    assert rep["PCB1.epcb2"]["fields"] == 1
    assert "preferenceConfig" in pcb.read_text(encoding="utf-8")


# ── 网表富化（2026-12-09）─────────────────────────────────────────────────
# 原理图读出来的引脚没有网络名，得从导出的 Protel 网表补。
# 这条链路在真实的 294 器件四层板上验证过：693/717 命中。

def test_enrich_fills_missing_net():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from enrich_pins import enrich

    rows = [{"ref": "U1", "pin": "1", "name": "VBAT", "net": ""},
            {"ref": "U1", "pin": "2", "name": "PC13", "net": ""}]
    idx = {("U1", "1"): "3V3"}
    out, hit = enrich(rows, idx)
    assert hit == 1
    assert out[0]["net"] == "3V3"
    assert out[1]["net"] == ""


def test_enrich_keeps_existing_net():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from enrich_pins import enrich

    rows = [{"ref": "U1", "pin": "1", "net": "OLD"}]
    out, hit = enrich(rows, {("U1", "1"): "NEW"})
    assert hit == 0
    assert out[0]["net"] == "OLD"


def test_enrich_does_not_mutate_input():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from enrich_pins import enrich

    rows = [{"ref": "U1", "pin": "1", "net": ""}]
    enrich(rows, {("U1", "1"): "3V3"})
    assert rows[0]["net"] == ""
