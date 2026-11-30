"""A small SMTP server for tests: it records what a client sends, over TLS or not.

It speaks enough of RFC 5321 for smtplib: EHLO, STARTTLS, AUTH PLAIN, MAIL,
RCPT, DATA, RSET and QUIT. `transcript` keeps every command with the TLS state
it arrived under, so a test can tell whether a credential crossed in clear.
"""

from __future__ import annotations

import contextlib
import socketserver
import ssl
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Sink:
    port: int = 0
    transcript: list[tuple[str, bool]] = field(default_factory=list)  # (command, under TLS)
    messages: list[tuple[str, list[str], bytes]] = field(default_factory=list)

    def commands(self, verb: str) -> list[tuple[str, bool]]:
        return [(line, tls) for line, tls in self.transcript if line.upper().startswith(verb)]


def make_certificate(directory: Path) -> tuple[Path, Path]:
    """A self-signed certificate for 127.0.0.1, made with the openssl command."""
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    return cert, key


@contextlib.contextmanager
def smtp_sink(*, certificate: tuple[Path, Path] | None = None, implicit_tls: bool = False,
              offer_starttls: bool = True, refuse_login: bool = False, refuse_recipients: bool = False,
              data_reply: bytes = b"250 ok\r\n", hang_up_after_data: bool = False,
              quit_reply: str | None = "221 bye"):
    """Run the server on a free loopback port for the length of the block.

    The last five options make it misbehave: `data_reply` answers the message,
    which the sink keeps unless the reply refuses it; `hang_up_after_data` closes
    the connection after that answer; a `quit_reply` of None closes it at QUIT."""
    sink = Sink()
    server_context = None
    if certificate:
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(*map(str, certificate))

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            connection = self.request
            tls = False
            try:
                if implicit_tls:
                    connection = server_context.wrap_socket(connection, server_side=True)
                    tls = True
                self._talk(connection, tls)
            except (OSError, ssl.SSLError):
                pass  # the client refused the certificate or went away
            finally:
                connection.close()

        def _talk(self, connection, tls):
            reader = connection.makefile("rb")

            def say(*lines: str) -> None:
                connection.sendall("".join(f"{line}\r\n" for line in lines).encode())

            say("220 sink")
            sender, recipients = "", []
            while line := reader.readline():
                text = line.decode(errors="replace").rstrip("\r\n")
                sink.transcript.append((text, tls))
                verb = text.split(" ", 1)[0].upper()
                if verb == "EHLO":
                    extensions = ["AUTH PLAIN"]
                    if server_context and offer_starttls and not tls:
                        extensions.append("STARTTLS")
                    say("250-sink", *[f"250-{e}" for e in extensions[:-1]], f"250 {extensions[-1]}")
                elif verb == "STARTTLS":
                    say("220 go ahead")
                    connection = server_context.wrap_socket(connection, server_side=True)
                    reader, tls = connection.makefile("rb"), True
                elif verb == "AUTH":
                    say("535 bad credentials" if refuse_login else "235 accepted")
                elif verb == "MAIL":
                    sender = text
                    say("250 ok")
                elif verb == "RCPT":
                    if refuse_recipients:
                        say("550 no such mailbox")
                        continue
                    recipients.append(text)
                    say("250 ok")
                elif verb == "DATA":
                    say("354 go ahead")
                    body = b""
                    while (chunk := reader.readline()) not in (b".\r\n", b""):
                        body += chunk
                    if data_reply[:1] not in (b"4", b"5"):
                        sink.messages.append((sender, recipients, body))
                    connection.sendall(data_reply)
                    if hang_up_after_data:
                        return
                elif verb == "QUIT":
                    if quit_reply:
                        say(quit_reply)
                    return
                else:
                    say("250 ok")

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    with Server(("127.0.0.1", 0), Handler) as server:
        sink.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield sink
        finally:
            server.shutdown()
            thread.join()
