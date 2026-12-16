import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    spec = importlib.util.spec_from_file_location("dispatcher", os.path.join(ROOT, "dispatcher.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_estimate_is_conservative():
    d = _load()
    assert d.estimate_tokens("") == 0
    assert d.estimate_tokens("abc") == 1
    assert d.estimate_tokens("abcd") == 2
    # Cyrillic is 2 bytes per char in UTF-8
    assert d.estimate_tokens("жжж") == 2


def test_budget_passes_and_refuses():
    d = _load()
    assert d.check_budget("", "x" * 300, reserve=100, num_ctx=1000) == 100
    with pytest.raises(d.ContextBudgetError):
        d.check_budget("", "x" * 3000, reserve=100, num_ctx=1000)


def test_write_reserve_scales_with_file(tmp_path):
    d = _load()
    assert d.write_reserve(None) == d.OUTPUT_RESERVE
    assert d.write_reserve(str(tmp_path / "missing.md")) == d.OUTPUT_RESERVE
    big = tmp_path / "big.js"
    big.write_text("x" * 60000, encoding="utf-8")
    assert d.write_reserve(str(big)) == 20000 * 5 // 4 + 512


def test_result_cut_off_or_window_full_is_an_error():
    d = _load()
    d.check_result({"done_reason": "stop", "prompt_eval_count": 10, "eval_count": 10}, num_ctx=100)
    with pytest.raises(d.ContextBudgetError):
        d.check_result({"done_reason": "length", "prompt_eval_count": 10, "eval_count": 10}, num_ctx=100)
    with pytest.raises(d.ContextBudgetError):
        d.check_result({"done_reason": "stop", "prompt_eval_count": 90, "eval_count": 10}, num_ctx=100)


def test_ollama_sends_num_ctx_and_checks_result(monkeypatch):
    d = _load()
    sent = {}

    def fake_post(url, payload, headers=None):
        sent.update(payload)
        return {"message": {"content": "ok"}, "done_reason": "stop",
                "prompt_eval_count": 5, "eval_count": 1}

    monkeypatch.setattr(d, "_post", fake_post)
    text, usage = d.ask_ollama("hi")
    assert text == "ok"
    assert sent["options"]["num_ctx"] == d.OLLAMA_NUM_CTX


def test_overflow_does_not_fall_back_to_deepseek(monkeypatch):
    d = _load()
    calls = []
    monkeypatch.setattr(d, "_post", lambda *a, **k: calls.append(a) or {})
    monkeypatch.setattr(d, "log_usage", lambda rec: None)
    monkeypatch.setattr(d, "OLLAMA_NUM_CTX", 1000)
    with pytest.raises(d.ContextBudgetError):
        d.dispatch("x" * 5000, force="ollama")
    assert calls == []  # nothing sent anywhere


def test_strip_fence():
    d = _load()
    assert d.strip_fence("```python\nx = 1\n```\n") == "x = 1"
    assert d.strip_fence("```\na\nb\n```") == "a\nb"
    assert d.strip_fence("x = 1\n") == "x = 1\n"
    # inner fences in markdown docs are kept
    doc = "# T\n\n```bash\nls\n```\n"
    assert d.strip_fence(doc) == doc
