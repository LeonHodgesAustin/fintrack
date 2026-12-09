"""Tests for ntfy.sh alert delivery (TLS setup and failure handling)."""

import builtins
import ssl
import urllib.error
from unittest.mock import MagicMock, patch

import certifi
import pytest

from fintrack import alerts


@pytest.fixture(autouse=True)
def _log_to_tmp(tmp_path, monkeypatch):
    # Keep alerts.log writes out of the repo root.
    monkeypatch.setattr(alerts, "_LOG_FILE", tmp_path / "alerts.log")


def _fake_urlopen():
    resp = MagicMock()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return MagicMock(return_value=resp)


class TestSslContext:
    def test_uses_certifi_bundle_with_verification_on(self):
        with patch.object(ssl, "create_default_context",
                          wraps=ssl.create_default_context) as spy:
            ctx = alerts._ssl_context()
        spy.assert_called_once_with(cafile=certifi.where())
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True

    def test_falls_back_to_default_when_certifi_missing(self, monkeypatch):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "certifi":
                raise ImportError("no certifi")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", fake_import)
        with patch.object(ssl, "create_default_context",
                          wraps=ssl.create_default_context) as spy:
            ctx = alerts._ssl_context()
        spy.assert_called_once_with()
        assert ctx.verify_mode == ssl.CERT_REQUIRED


class TestSendAlert:
    def test_no_topic_is_log_only(self, tmp_path):
        with patch("urllib.request.urlopen") as urlopen:
            assert alerts.send_alert("t", "b") is True
        urlopen.assert_not_called()
        assert "t" in (tmp_path / "alerts.log").read_text(encoding="utf-8")

    def test_delivery_passes_tls_context(self):
        urlopen = _fake_urlopen()
        with patch("urllib.request.urlopen", urlopen):
            ok = alerts.send_alert("Title", "Body", ntfy_topic="topic",
                                   ntfy_server="https://ntfy.example/")
        assert ok is True
        req = urlopen.call_args.args[0]
        assert req.full_url == "https://ntfy.example/topic"
        assert isinstance(urlopen.call_args.kwargs["context"], ssl.SSLContext)

    def test_certificate_error_returns_false(self, capsys):
        err = urllib.error.URLError(ssl.SSLCertVerificationError(
            "certificate verify failed: certificate has expired"))
        with patch("urllib.request.urlopen", side_effect=err):
            ok = alerts.send_alert("Title", "Body", ntfy_topic="topic")
        assert ok is False
        assert "ntfy.sh delivery failed" in capsys.readouterr().out

    def test_batch_counts_deliveries(self):
        with patch("urllib.request.urlopen", _fake_urlopen()):
            sent = alerts.send_batch(
                [{"title": "a", "body": "x"}, {"title": "b", "body": "y"}],
                ntfy_topic="topic",
            )
        assert sent == 2
