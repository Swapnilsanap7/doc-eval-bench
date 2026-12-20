import os
import pytest
from doc_eval.pipelines.base import call_with_backoff
from doc_eval.pipelines.pymupdf_mini import PyMuPDFMiniPipeline
from doc_eval.pipelines.native_vlm import NativeVLMPipeline


def test_backoff_retries_rate_limit(monkeypatch):
    monkeypatch.setattr("doc_eval.pipelines.base.time.sleep", lambda s: None)
    calls = {"n": 0}
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("Error code: 429 - Provider returned error")
        return "ok"
    assert call_with_backoff(flaky) == "ok"
    assert calls["n"] == 3


def test_backoff_fails_fast_on_bad_model(monkeypatch):
    monkeypatch.setattr("doc_eval.pipelines.base.time.sleep", lambda s: None)
    calls = {"n": 0}
    def bad():
        calls["n"] += 1
        raise RuntimeError("Error code: 400 - decisions model cannot be used")
    with pytest.raises(RuntimeError):
        call_with_backoff(bad)
    assert calls["n"] == 1


def test_openrouter_only_defaults(monkeypatch):
    for k in list(os.environ):
        if k.endswith("_API_KEY"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("DOC_EVAL_OPENROUTER_MODEL", raising=False)
    pipe = PyMuPDFMiniPipeline()
    assert pipe.model_id.endswith(":free")
    assert pipe.has_live_credentials()
    vlm = NativeVLMPipeline()
    assert "/" in vlm.model_id and vlm.has_live_credentials()
