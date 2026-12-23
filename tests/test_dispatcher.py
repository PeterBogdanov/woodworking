import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    spec = importlib.util.spec_from_file_location("dispatcher", os.path.join(ROOT, "dispatcher.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _answer(finish):
    return {"choices": [{"finish_reason": finish, "message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}}


def test_every_task_goes_to_deepseek(monkeypatch):
    d = _load()
    sent, logged = [], []
    monkeypatch.setattr(d, "_post", lambda url, payload, headers=None: sent.append((url, payload["model"])) or _answer("stop"))
    monkeypatch.setattr(d, "log_usage", logged.append)
    assert d.dispatch("translate") == "ok"
    assert sent == [("https://api.deepseek.com/v1/chat/completions", "deepseek-flash")]
    assert [(r["provider"], r["total_tokens"]) for r in logged] == [("deepseek", 6)]


def test_answer_that_was_cut_off_is_not_written(monkeypatch, tmp_path):
    d = _load()
    target = tmp_path / "doc.md"
    target.write_text("whole\n", encoding="utf-8")
    monkeypatch.setattr(d, "_post", lambda *a, **k: _answer("length"))
    monkeypatch.setattr(d, "log_usage", lambda rec: None)
    monkeypatch.setattr("sys.argv", ["dispatcher.py", "translate", "--write", str(target)])
    with pytest.raises(SystemExit) as e:
        d.main()
    assert e.value.code == 2 and target.read_text(encoding="utf-8") == "whole\n"


def test_strip_fence():
    d = _load()
    assert d.strip_fence("```python\nx = 1\n```\n") == "x = 1"
    assert d.strip_fence("```\na\nb\n```") == "a\nb"
    assert d.strip_fence("x = 1\n") == "x = 1\n"
    # inner fences in markdown docs are kept
    doc = "# T\n\n```bash\nls\n```\n"
    assert d.strip_fence(doc) == doc
