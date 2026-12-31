"""Prompts must load from a Windows checkout, where Git converts line endings to CRLF."""

from __future__ import annotations

from pathlib import Path

import pytest

import ai.prompts as prompts

NAMES = sorted(p.parent.name for p in prompts.PROMPTS_DIR.glob("*/v1.md"))


@pytest.mark.parametrize("name", NAMES)
def test_crlf_prompt_files_load_like_unix_ones(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    expected = prompts.load_prompt(name)
    original = (prompts.PROMPTS_DIR / name / "v1.md").read_bytes().replace(b"\r\n", b"\n")
    (tmp_path / name).mkdir()
    (tmp_path / name / "v1.md").write_bytes(original.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(prompts, "PROMPTS_DIR", tmp_path)
    prompts.load_prompt.cache_clear()
    loaded = prompts.load_prompt(name)
    prompts.load_prompt.cache_clear()
    assert (loaded.system, loaded.template, loaded.sha256) == (expected.system, expected.template, expected.sha256)
