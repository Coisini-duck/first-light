"""Skill 安装：装得对、不覆盖已有、目标目录结构正确。

这一层看起来琐碎，但"装了但 Agent 找不到"是最难查的问题——
宿主只认固定路径，装错地方等于没装。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import install_skill                     # noqa: E402


def test_source_skill_exists():
    assert (ROOT / "skills" / "first-light" / "SKILL.md").exists()


def test_install_creates_expected_layout(tmp_path):
    target = install_skill.install(tmp_path)
    assert target == tmp_path / "first-light"
    md = target / "SKILL.md"
    assert md.exists()
    text = md.read_text(encoding="utf-8")
    assert text.startswith("---")          # frontmatter
    assert "name: first-light" in text


def test_refuses_to_overwrite_without_force(tmp_path):
    install_skill.install(tmp_path)
    with pytest.raises(SystemExit):
        install_skill.install(tmp_path)


def test_force_overwrites(tmp_path):
    install_skill.install(tmp_path)
    target = install_skill.install(tmp_path, force=True)
    assert (target / "SKILL.md").exists()


def test_agents_md_exists_and_has_hard_rules():
    agents = ROOT / "AGENTS.md"
    assert agents.exists()
    text = agents.read_text(encoding="utf-8")
    assert "不许自己烧板子" in text
    assert "GEN" in text        # 归因边界
