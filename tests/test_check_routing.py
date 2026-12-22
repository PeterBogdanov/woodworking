import datetime
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    spec = importlib.util.spec_from_file_location(
        "check_routing", os.path.join(ROOT, "scripts", "check_routing.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_requires_model_trailer():
    cr = _load()
    problems = cr.check("fix: something\n", ["boardcam/x.py"], since=None)
    assert any("Model:" in p for p in problems)


def test_code_commit_needs_no_usage_record(tmp_path):
    cr = _load()
    problems = cr.check("feat: x\n\nModel: deepseek-flash\n",
                        ["boardcam/cam/ops.py"], since=None,
                        usage_log=str(tmp_path / "nope.jsonl"))
    assert problems == []


def test_docs_only_requires_dispatcher_record(tmp_path):
    cr = _load()
    log = tmp_path / "usage.jsonl"
    problems = cr.check("docs: x\n\nModel: deepseek-flash\n", ["docs/jobs.md"],
                        since=None, usage_log=str(log))
    assert any("dispatcher.py" in p for p in problems)

    log.write_text('{"ts": "2026-12-16T20:00:00+00:00", "model": "qwen3-coder:30b"}\n',
                   encoding="utf-8")
    problems = cr.check("docs: x\n\nModel: deepseek-flash\n", ["docs/jobs.md"],
                        since=None, usage_log=str(log))
    assert problems == []


def test_record_must_be_after_previous_commit(tmp_path):
    cr = _load()
    log = tmp_path / "usage.jsonl"
    log.write_text('{"ts": "2026-01-01T00:00:00+00:00", "model": "qwen3-coder:30b"}\n',
                   encoding="utf-8")
    since = datetime.datetime.fromisoformat("2026-06-01T00:00:00+00:00")
    problems = cr.check("docs: x\n\nModel: m\n", ["README.md"], since=since,
                        usage_log=str(log))
    assert any("dispatcher.py" in p for p in problems)


def test_mixed_commit_is_not_docs_only(tmp_path):
    cr = _load()
    problems = cr.check("feat: x\n\nModel: m\n", ["docs/jobs.md", "boardcam/x.py"],
                        since=None, usage_log=str(tmp_path / "nope.jsonl"))
    assert problems == []


def test_docs_only_by_lead_needs_no_record(tmp_path):
    cr = _load()
    log = str(tmp_path / "nope.jsonl")
    for model in ("lead", "claude-opus-5-6"):
        assert cr.check("docs: x\n\nModel: %s\n" % model, ["README.md"], usage_log=log) == []


def test_lead_signature_does_not_cover_a_delegated_model(tmp_path):
    cr = _load()
    problems = cr.check("docs: x\n\nModel: qwen3-coder:30b, claude-opus-5-6 (review)\n",
                        ["README.md"], usage_log=str(tmp_path / "nope.jsonl"))
    assert any("dispatcher.py" in p for p in problems)
