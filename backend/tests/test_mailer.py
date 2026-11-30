"""The sign-in email against a real SMTP conversation (backend/app/services/mailer.py)."""

from __future__ import annotations

import email
import email.policy
import logging
import shutil
import ssl

import pytest

from app.config import settings
from app.services import mailer
from tests.smtp_sink import make_certificate, smtp_sink

RECIPIENT = "mario@example.com"
TOKEN = "t" * 43
PASSWORD = "mail-password-for-tests"


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    if shutil.which("openssl") is None:
        pytest.skip("the openssl command is not installed")
    return make_certificate(tmp_path_factory.mktemp("smtp"))


@pytest.fixture
def mail(monkeypatch):
    """Point the mailer at a sink; `credential` adds a user and a password."""
    monkeypatch.setattr(settings, "public_url", "https://vendocasa.example")
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_sender", "noreply@vendocasa.example")

    def _point(sink, security, credential=True):
        monkeypatch.setattr(settings, "smtp_port", sink.port)
        monkeypatch.setattr(settings, "smtp_security", security)
        monkeypatch.setattr(settings, "smtp_user", "noreply@vendocasa.example" if credential else "")
        monkeypatch.setattr(settings, "smtp_password", PASSWORD if credential else "")

    return _point


@pytest.fixture
def trusted(monkeypatch, certificate):
    """Trust the test certificate as a public authority would be trusted."""
    real = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda: real(cafile=str(certificate[0])))


@pytest.mark.asyncio
async def test_the_message_is_italian_and_has_one_recipient(mail):
    with smtp_sink() as sink:
        mail(sink, "none", credential=False)
        await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    (sender, recipients, raw), = sink.messages
    assert sender.startswith("mail FROM:<noreply@vendocasa.example>")
    assert recipients == [f"rcpt TO:<{RECIPIENT}>"]
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert message["To"] == RECIPIENT
    assert message["From"] == "VendoCasa <noreply@vendocasa.example>"
    assert message["Subject"] == "Il tuo link per entrare in VendoCasa"
    assert not any(message.get(h) for h in ("Cc", "Bcc", "Reply-To"))
    link = f"https://vendocasa.example/#accesso={TOKEN}"
    text = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert link in text and f'href="{link}"' in html
    for part in (text, html):
        assert "vale una sola volta e scade dopo 60 minuti" in part
        assert "Se non hai chiesto tu di entrare" in part


@pytest.mark.asyncio
@pytest.mark.parametrize("security", ["starttls", "tls"])
async def test_the_credential_crosses_only_a_checked_tls_connection(mail, certificate, trusted, security):
    with smtp_sink(certificate=certificate, implicit_tls=security == "tls") as sink:
        mail(sink, security)
        await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert len(sink.messages) == 1
    assert [tls for _line, tls in sink.commands("AUTH")] == [True]
    assert all(tls for _line, tls in sink.commands("MAIL") + sink.commands("RCPT"))


@pytest.mark.asyncio
@pytest.mark.parametrize("security", ["starttls", "tls"])
async def test_an_untrusted_certificate_gets_no_credential_and_no_message(mail, certificate, security, caplog):
    with smtp_sink(certificate=certificate, implicit_tls=security == "tls") as sink:
        mail(sink, security)
        with caplog.at_level(logging.DEBUG), pytest.raises(mailer.DeliveryFailed):
            await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert sink.commands("AUTH") == [] and sink.messages == []
    for secret in (RECIPIENT, TOKEN, PASSWORD):
        assert secret not in caplog.text


@pytest.mark.asyncio
async def test_a_server_without_starttls_gets_no_credential(mail):
    with smtp_sink() as sink:
        mail(sink, "starttls")
        with pytest.raises(mailer.DeliveryFailed):
            await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert sink.commands("AUTH") == [] and sink.messages == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("misbehaviour", "reason"), [
    ({"refuse_recipients": True}, "SMTPRecipientsRefused"),
    ({"refuse_data": True}, "SMTPDataError"),
])
async def test_an_explicit_refusal_is_certain_and_names_no_address(mail, caplog, misbehaviour, reason):
    with smtp_sink(**misbehaviour) as sink, caplog.at_level(logging.DEBUG):
        mail(sink, "none", credential=False)
        with pytest.raises(mailer.DeliveryFailed) as info:
            await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert info.value.certain and sink.messages == []
    assert reason in caplog.text
    for secret in (RECIPIENT, TOKEN):
        assert secret not in caplog.text


@pytest.mark.asyncio
async def test_a_refused_login_and_an_unreachable_server_are_certain(mail, certificate, trusted):
    with smtp_sink(certificate=certificate, refuse_login=True) as sink:
        mail(sink, "starttls")
        with pytest.raises(mailer.DeliveryFailed) as info:
            await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert info.value.certain and sink.messages == []
    with pytest.raises(mailer.DeliveryFailed) as info:  # the sink has closed its port
        await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert info.value.certain


@pytest.mark.asyncio
async def test_a_connection_lost_after_the_data_leaves_the_outcome_unknown(mail):
    with smtp_sink(hang_up_after_data=True) as sink:
        mail(sink, "none", credential=False)
        with pytest.raises(mailer.DeliveryFailed) as info:
            await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert len(sink.messages) == 1  # the server did take it
    assert not info.value.certain


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["500 what?", "421 too busy", None])
async def test_an_error_at_quit_is_a_delivered_message(mail, reply):
    with smtp_sink(quit_reply=reply) as sink:
        mail(sink, "none", credential=False)
        await mailer.send_sign_in_link(RECIPIENT, TOKEN)
    assert len(sink.messages) == 1


SAFE = {"public_url": "https://vendocasa.example", "smtp_security": "starttls",
        "smtp_user": "noreply@vendocasa.example", "smtp_password": PASSWORD}
LOCAL = {"public_url": "http://127.0.0.1:8098", "smtp_security": "none", "smtp_user": "", "smtp_password": ""}


@pytest.mark.parametrize("unsafe", [
    {"smtp_security": "optional"},
    {"smtp_security": "none"},
    {"smtp_security": "none", "smtp_user": "", "smtp_password": ""},  # the link itself would cross in clear
    {**LOCAL, "smtp_password": PASSWORD},
    {**LOCAL, "public_url": ""},
    {"public_url": "http://vendocasa.example"},
    {"public_url": "https://vendocasa.example/app"},
    {"public_url": "https://user@vendocasa.example"},
    {"public_url": "javascript:alert(1)"},
])
def test_an_unsafe_configuration_refuses_to_start(monkeypatch, unsafe):
    for name, value in SAFE.items():
        monkeypatch.setattr(settings, name, value)
    mailer.check_configuration()  # safe as it stands
    for name, value in unsafe.items():
        monkeypatch.setattr(settings, name, value)
    with pytest.raises(RuntimeError):
        mailer.check_configuration()


def test_a_loopback_site_and_a_local_mail_catcher_are_allowed(monkeypatch):
    for name, value in LOCAL.items():
        monkeypatch.setattr(settings, name, value)
    mailer.check_configuration()
