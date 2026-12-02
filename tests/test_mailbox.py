"""docs/safety.md, "Reading job-alert email". A tiny fake IMAP server on localhost records the real wire commands."""
import imaplib
import json
import re
import socketserver
import threading
from email.message import EmailMessage

import pytest

from conftest import run_cli
from jobsearch_agent import alerts, emailconfig, mailbox, paths, profile as P

ADDRESS = "someone@gmail.com"
PASSWORD = "abcdefghijklmnop"


def message(sender, subject, url, msg_id, to=ADDRESS):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, to, subject, msg_id
    m.set_content("see html")
    m.add_alternative(f'<a href="{url}">Help Desk Technician</a>', subtype="html")
    return bytes(m)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, messages, password=PASSWORD):
        self.messages, self.password, self.commands = messages, password, []
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def connect(self, host):
        return imaplib.IMAP4("127.0.0.1", self.server_address[1], timeout=5)


class Handler(socketserver.StreamRequestHandler):
    def send(self, data):
        self.wfile.write(data if isinstance(data, bytes) else data.encode() + b"\r\n")

    def handle(self):
        server = self.server
        self.send("* OK ready")
        for line in self.rfile:
            tag, _, command = line.decode().strip().partition(" ")
            server.commands.append(command)
            upper = command.upper()
            if upper.startswith("CAPABILITY"):
                self.send("* CAPABILITY IMAP4rev1")
            elif upper.startswith("LOGIN"):
                if server.password not in command:
                    self.send(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials for {ADDRESS}")
                    continue
            elif upper.startswith("EXAMINE"):
                folders = getattr(server, "folders", None)
                if folders is not None and command.split(" ", 1)[1] not in folders:
                    self.send(f"{tag} NO [NONEXISTENT] Unknown Mailbox")
                    continue
                self.send(f"* {len(server.messages)} EXISTS")
                self.send(f"{tag} OK [READ-ONLY] done")
                continue
            elif upper.startswith("UID SEARCH"):
                domain = re.search(r'FROM "([^"]+)"', command).group(1)
                hits = [str(i) for i, raw in enumerate(server.messages, 1)
                        if domain.encode() in raw.split(b"\nTo:")[0]]
                self.send("* SEARCH " + " ".join(hits))
            elif upper.startswith("UID FETCH"):
                uid = int(command.split()[2])
                raw = server.messages[uid - 1]
                if "HEADER.FIELDS" in upper:
                    head = b"\r\n".join(l for l in raw.replace(b"\r\n", b"\n").split(b"\n\n")[0].split(b"\n")
                                        if l.lower().startswith((b"from:", b"subject:", b"message-id:"))) + b"\r\n\r\n"
                    size = getattr(server, "reported_size", len(raw))
                    prefix = f"* {uid} FETCH (UID {uid} RFC822.SIZE {size} BODY[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID)]"
                    self.send(f"{prefix} {{{len(head)}}}")
                    self.wfile.write(head + b")\r\n")
                else:
                    self.send(f"* {uid} FETCH (UID {uid} BODY[] {{{len(raw)}}}")
                    self.wfile.write(raw + b")\r\n")
            elif upper.startswith("LOGOUT"):
                self.send("* BYE")
                self.send(f"{tag} OK bye")
                return
            else:
                self.send(f"{tag} BAD not supported")
                continue
            self.send(f"{tag} OK done")


MESSAGES = [
    message("LinkedIn <jobalerts-noreply@linkedin.com>", "New Security Analyst jobs",
            f"https://www.linkedin.com/comm/jobs/view/1?email={ADDRESS}", "<a@x>"),
    message("Dice <alerts@dice.com>", "Jobs for you", "https://www.dice.com/job-detail/2", "<b@x>"),
    message("LinkedIn <security-noreply@linkedin.com>", "Reset your password",
            "https://www.linkedin.com/reset?token=TOPSECRET", "<c@x>"),
    message("Fake <jobs@linkedin.com.evil.example>", "Jobs", "https://evil.example/j", "<d@x>"),
    message("Friend <friend@mail.example>", "linkedin.com is neat", "https://mail.example/j", "<e@x>"),
]


@pytest.fixture
def server():
    s = Server(MESSAGES)
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def me(home, monkeypatch):
    run_cli("init", "--user", "me", "--name", "T", "--template", "it-security-south-florida")
    monkeypatch.setenv("JSA_IMAP_PASSWORD", PASSWORD)
    configure(enabled=True, permitted=True)
    run_cli("--user", "me", "profile", "approve")
    return "me"


def configure(enabled, permitted, address=ADDRESS):
    path = paths.profile_path("me")
    prof = P.load(path)
    prof["search"]["email_alerts"] = {"enabled": enabled, "address": address}
    prof["permissions"]["may_read_email"] = permitted
    P.save(prof, path)


def fetch(capsys, monkeypatch, server, *extra):
    monkeypatch.setattr(mailbox, "connect_tls", server.connect)
    capsys.readouterr()
    run_cli("--user", "me", "email", "fetch", *extra)
    return json.loads(capsys.readouterr().out)


def test_the_mailbox_is_only_ever_read(me, server, capsys, monkeypatch):
    fetch(capsys, monkeypatch, server)
    verbs = {" ".join(c.upper().split()[: 2 if c.upper().startswith("UID") else 1]) for c in server.commands}
    assert verbs == {"CAPABILITY", "LOGIN", "EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}
    for command in server.commands:
        if command.upper().startswith("UID FETCH"):
            items = command.split(" ", 3)[3].upper().replace("RFC822.SIZE", "").replace("BODY.PEEK[", "")
            assert "BODY[" not in items and "RFC822" not in items, command


def test_only_job_alerts_are_downloaded(me, server, capsys, monkeypatch):
    out = fetch(capsys, monkeypatch, server)
    bodies = [c.split()[2] for c in server.commands if c.endswith("(BODY.PEEK[])")]
    assert bodies == ["1", "2"]        # not the password reset, the imitator or the friend
    assert out["stages"]["messages"] == 2 and out["stages"]["queued"] == 2
    assert out["exclusion_reasons"] == {"account security message, not downloaded": 1,
                                        "not from a job-alert sender, not downloaded": 1}


def test_stores_links_but_no_addresses_bodies_or_password(me, server, capsys, monkeypatch):
    out = fetch(capsys, monkeypatch, server)
    stored = paths.review_queue_path(me).read_text(encoding="utf-8")
    logged = paths.history_path(me).read_text(encoding="utf-8")
    for text in (stored, logged, json.dumps(out)):
        assert ADDRESS not in text and "someone%40" not in text and PASSWORD not in text
        assert "see html" not in text and "TOPSECRET" not in text and "<a@x>" not in text
    assert "linkedin.com/comm/jobs/view/1" in stored and "view/1" not in logged


def test_a_second_run_downloads_nothing_again(me, server, capsys, monkeypatch):
    fetch(capsys, monkeypatch, server)
    server.commands.clear()
    out = fetch(capsys, monkeypatch, server)
    assert not [c for c in server.commands if c.endswith("(BODY.PEEK[])")]
    assert out["stages"]["queued"] == 0 and out["stages"]["already_imported"] == 2


def test_oversized_messages_are_queued_for_review(me, server, capsys, monkeypatch):
    monkeypatch.setattr(alerts, "MAX_BYTES", 10)
    fetch(capsys, monkeypatch, server)
    entries = alerts.load_queue(paths.review_queue_path(me))
    assert len(entries) == 2 and all("too large" in e["reason"] for e in entries)


def test_search_window_uses_recency_or_days(me, server, capsys, monkeypatch):
    fetch(capsys, monkeypatch, server, "--days", "3")
    searches = [c for c in server.commands if c.upper().startswith("UID SEARCH")]
    assert len(searches) == len(mailbox.SENDERS) and all(re.search(r"SINCE \d{1,2}-[A-Z][a-z]{2}-\d{4}", c) for c in searches)


@pytest.mark.parametrize("enabled,permitted,password", [
    (False, True, True), (True, False, True), (True, True, False), (False, False, False),
])
def test_never_connects_unless_every_switch_is_on(me, capsys, monkeypatch, enabled, permitted, password):
    configure(enabled, permitted)
    run_cli("--user", "me", "profile", "approve")
    if not password:
        monkeypatch.delenv("JSA_IMAP_PASSWORD")
    monkeypatch.setattr(mailbox, "connect_tls", lambda host: pytest.fail("connected"))
    with pytest.raises(SystemExit, match="not ready"):
        run_cli("--user", "me", "email", "fetch")


def test_draft_profile_never_connects(me, monkeypatch):
    P.mark_changed(paths.profile_path(me), "edit")
    monkeypatch.setattr(mailbox, "connect_tls", lambda host: pytest.fail("connected"))
    with pytest.raises(SystemExit, match="draft"):
        run_cli("--user", "me", "email", "fetch")


def test_login_failure_reveals_nothing(me, capsys, monkeypatch):
    server = Server(MESSAGES, password="different")
    monkeypatch.setattr(mailbox, "connect_tls", server.connect)
    with pytest.raises(SystemExit) as stop:
        run_cli("--user", "me", "email", "fetch")
    text = str(stop.value) + capsys.readouterr().out
    assert "login failed" in text and ADDRESS not in text and PASSWORD not in text
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("folder", ['INBOX"\r\nA STORE 1 +FLAGS (\\Deleted)', "a\nb"])
def test_a_folder_name_cannot_inject_commands(folder):
    with pytest.raises(mailbox.MailError):
        mailbox.quote_folder(folder)


def test_tls_connection_is_verified(monkeypatch):
    seen = {}

    def fake(host, port, ssl_context, timeout):
        seen.update(host=host, port=port, context=ssl_context)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", fake)
    mailbox.connect_tls("imap.gmail.com")
    assert (seen["host"], seen["port"]) == ("imap.gmail.com", 993)
    assert seen["context"].check_hostname and seen["context"].verify_mode.name == "CERT_REQUIRED"


# ---- credential store ----
class FakeStore:
    def __init__(self):
        self.saved = {}

    def get_password(self, service, user):
        return self.saved.get((service, user))

    def set_password(self, service, user, value):
        self.saved[(service, user)] = value

    def delete_password(self, service, user):
        del self.saved[(service, user)]


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(emailconfig, "_keyring", lambda: fake)
    return fake


def test_setup_saves_to_the_credential_store_without_echoing(me, store, capsys, monkeypatch):
    monkeypatch.delenv("JSA_IMAP_PASSWORD")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("getpass.getpass", lambda prompt: "abcd efgh ijkl mnop")
    capsys.readouterr()
    run_cli("--user", "me", "email", "setup")
    assert store.saved == {("jsa-imap", ADDRESS): PASSWORD}
    assert "abcd" not in capsys.readouterr().out
    assert emailconfig.password(ADDRESS).reveal() == PASSWORD
    run_cli("--user", "me", "email", "status")
    assert json.loads(capsys.readouterr().out)["password_source"] == "credential store"
    run_cli("--user", "me", "email", "forget")
    assert store.saved == {} and emailconfig.password(ADDRESS) is None


def test_status_names_the_password_source(me, store, capsys):
    capsys.readouterr()
    run_cli("--user", "me", "email", "status")
    status = json.loads(capsys.readouterr().out)
    assert status["password_source"] == "environment variable" and status["settings_complete"] is True


def test_setup_refuses_without_a_terminal(me, store, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="terminal"):
        run_cli("--user", "me", "email", "setup")
    assert store.saved == {}


def test_setup_without_a_credential_store_explains_the_alternative(me, monkeypatch):
    monkeypatch.setattr(emailconfig, "_keyring", lambda: None)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    with pytest.raises(SystemExit, match="JSA_IMAP_PASSWORD"):
        run_cli("--user", "me", "email", "setup")


def test_size_is_enforced_even_if_the_server_misreports_it(me, capsys, monkeypatch):
    server = Server(MESSAGES[:1])
    server.reported_size = 1
    monkeypatch.setattr(alerts, "MAX_BYTES", 10)
    fetch(capsys, monkeypatch, server)
    entry, = alerts.load_queue(paths.review_queue_path(me))
    assert "too large" in entry["reason"] and entry["url"] == ""
    server.shutdown()
    server.server_close()


def test_oversized_subjects_are_scrubbed_too(me, capsys, monkeypatch):
    server = Server([message("jobs@dice.com", f"Jobs for {ADDRESS}", "https://www.dice.com/1", "<big@x>")])
    monkeypatch.setattr(alerts, "MAX_BYTES", 10)
    fetch(capsys, monkeypatch, server)
    assert ADDRESS not in paths.review_queue_path(me).read_text(encoding="utf-8")
    server.shutdown()
    server.server_close()


def test_reads_a_gmail_label(me, capsys, monkeypatch):
    server = Server(MESSAGES)
    server.folders = {'"Job Alerts"'}
    prof = P.load(paths.profile_path(me))
    prof["search"]["email_alerts"]["folder"] = "Job Alerts"
    P.save(prof, paths.profile_path(me))
    out = fetch(capsys, monkeypatch, server)
    assert 'EXAMINE "Job Alerts"' in server.commands and out["stages"]["queued"] == 2
    server.shutdown()
    server.server_close()


def test_a_missing_label_is_explained_and_logged(me, monkeypatch):
    server = Server(MESSAGES)
    server.folders = set()
    monkeypatch.setattr(mailbox, "connect_tls", server.connect)
    with pytest.raises(SystemExit, match="wasn't found.*Show in IMAP"):
        run_cli("--user", "me", "email", "fetch")
    assert "email_fetch_failed" in paths.history_path(me).read_text(encoding="utf-8")
    assert not any(c.upper().startswith("UID") for c in server.commands)
    server.shutdown()
    server.server_close()
