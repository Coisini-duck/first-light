"""验证记录的结构约束。

赛制要求：每家通过验证的厂商须注明**模型名称及版本**，并附**测试样例、预期结果及运行命令**。
这四项缺一项就按字面不合格，所以用测试把它们钉住——以后加厂商漏字段会当场红。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VERIFIED = ROOT / "docs" / "verified"
REQUIRED = ("provider", "model", "model_version", "version_source",
            "verified_at", "command", "expected", "task", "score")


def _records():
    return sorted(VERIFIED.glob("*.json"))


def test_has_records():
    assert _records(), "docs/verified 下应当有验证记录"


@pytest.mark.parametrize("f", _records(), ids=lambda p: p.stem)
def test_record_has_required_fields(f):
    d = json.loads(f.read_text(encoding="utf-8"))
    for k in REQUIRED:
        assert k in d, f"{f.name} 缺字段 {k}"
        assert str(d[k]).strip(), f"{f.name} 的 {k} 是空的"


@pytest.mark.parametrize("f", _records(), ids=lambda p: p.stem)
def test_version_is_not_a_guess(f):
    """版本必须有来源说明；查不到就明说查不到，不许编。"""
    d = json.loads(f.read_text(encoding="utf-8"))
    src = d["version_source"]
    assert any(k in src for k in ("/models", "别名", "未开放", "按调用名")), \
        f"{f.name} 的 version_source 看不出依据：{src!r}"


def test_README_lists_every_verified_provider():
    """README 的厂商表要覆盖所有实测通过的记录，别出现「记录里有、README 没写」。"""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for f in _records():
        d = json.loads(f.read_text(encoding="utf-8"))
        assert d["model"] in readme, f"{f.stem} 的模型名没出现在 README 里"


def test_readme_carries_contest_topic():
    """参赛话题必须完整保留，错一个字等于没带。"""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "#嘉立创EDA AI生态热身赛" in readme
