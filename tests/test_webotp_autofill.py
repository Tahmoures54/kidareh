"""Regression tests for timing-sensitive browser SMS OTP autofill."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_webotp_listener_starts_before_sms_request():
    source = (ROOT / "static/js/auth-pages.js").read_text(encoding="utf-8")
    phone_step = source.index('if (currentStep === "phone")')
    listener_start = source.index("startWebOtp();", phone_step)
    sms_request = source.index('await api("request-otp"', phone_step)
    assert listener_start < sms_request


def test_webotp_code_is_buffered_until_code_step_is_visible():
    source = (ROOT / "static/js/auth-pages.js").read_text(encoding="utf-8")
    assert "let pendingOtpCode = \"\";" in source
    assert "pendingOtpCode = code;" in source
    assert "applyPendingOtp();" in source
    assert "autoSubmitPending = true;" in source


def test_login_and_registration_keep_native_one_time_code_autofill():
    for relative_path in (
        "templates/pages/auth/login.html",
        "templates/pages/auth/register.html",
    ):
        source = (ROOT / relative_path).read_text(encoding="utf-8")
        assert 'autocomplete="one-time-code"' in source
        assert 'inputmode="numeric"' in source
