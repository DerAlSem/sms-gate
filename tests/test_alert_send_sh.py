"""The shared alert sender, driven end to end with a fake curl.

These cover a shell script rather than the app, and they exist because the defect they guard
against was not a logic error anybody could have spotted by reading: the relay was wired into
two of the three scripts that raise alerts, and the third — the one whose alert had actually
been lost — kept posting directly. Three copies of a delivery path is the bug. One copy with
tests is the fix, and the tests are what stop the next fix from reaching two thirds of it.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SENDER = Path(__file__).resolve().parent.parent / "deploy" / "alert-send.sh"

RELAY = "http://relay.invalid"
DIRECT = "https://api.telegram.org"


@pytest.fixture
def env(tmp_path):
    """A fake curl on PATH, plus the paths the sender writes to."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "curl-calls"
    sent = tmp_path / "curl-args"
    fail_list = tmp_path / "curl-fails"
    fail_list.write_text("")

    # Records every invocation — the URL separately from the whole argument list, so a test can
    # count attempts without the payload, and read the payload when that is the point. Written
    # as a script rather than mocked, because what is under test is the shell's own control flow.
    (bin_dir / "curl").write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do case "$a" in http*) echo "$a" >> {calls} ;; esac; done\n'
        f'echo "$*" >> {sent}\n'
        f'while read -r bad; do [ -n "$bad" ] || continue\n'
        f'  for a in "$@"; do case "$a" in *"$bad"*) exit 7 ;; esac; done\n'
        f'done < {fail_list}\n'
        "exit 0\n"
    )
    (bin_dir / "curl").chmod(0o755)

    return {
        "bin": bin_dir,
        "calls": calls,
        "sent": sent,
        "fail_list": fail_list,
        "spool": tmp_path / "spool",
        "tmp": tmp_path,
    }


def run(env, *args, **overrides):
    e = dict(os.environ)
    e["PATH"] = f"{env['bin']}:{e['PATH']}"
    e.update(
        ALERT_BOT_TOKEN="TOK",
        ALERT_CHAT_ID="CHAT",
        ALERT_RELAY_BASE=RELAY,
        ALERT_ENV_FILE=str(env["tmp"] / "nonexistent.env"),
        ALERT_SPOOL=str(env["spool"]),
    )
    e.update({k: str(v) for k, v in overrides.items()})
    return subprocess.run(
        ["sh", str(SENDER), *args], env=e, capture_output=True, text=True, timeout=30
    )


def urls(env):
    if not env["calls"].exists():
        return []
    return [line for line in env["calls"].read_text().splitlines() if line]


def fail(env, *bases):
    env["fail_list"].write_text("".join(f"{b}\n" for b in bases))


def payloads(env):
    return env["sent"].read_text() if env["sent"].exists() else ""


def spool_lines(env):
    if not env["spool"].exists():
        return []
    return [line for line in env["spool"].read_text().splitlines() if line]


# --- the ordinary path ---


def test_relay_is_tried_before_the_direct_route(env):
    """Deliberate: the relay is the route that survives the outage the alert reports."""
    r = run(env, "hello")
    assert r.returncode == 0, r.stderr
    assert urls(env)[0].startswith(RELAY)
    assert len(urls(env)) == 1, "the direct route should not be touched once the relay works"


def test_direct_route_is_the_fallback(env):
    fail(env, "relay.invalid")
    r = run(env, "hello")
    assert r.returncode == 0, r.stderr
    assert [u.split("/bot")[0] for u in urls(env)] == [RELAY, DIRECT]


def test_missing_credentials_are_a_fault_not_a_delivered_alert(env):
    """Observed three times on 19–20 August 2026: 'no alert credentials; would have
    said:' followed by the whole text of an alert nobody received — and exit zero, which
    tells systemd the alert was delivered. A configuration fault that hides alerts has to
    fail at least as loudly as the alerts it ate; exit 2 is the sender's name for it."""
    r = run(env, "hello", ALERT_BOT_TOKEN="", ALERT_CHAT_ID="")
    assert r.returncode == 2
    assert urls(env) == []
    assert "hello" in r.stderr, "the text is evidence — it stays in the log"
    assert spool_lines(env) == [], "there is nobody to deliver it to later either"


def test_a_missing_chat_id_alone_is_the_same_fault(env):
    r = run(env, "hello", ALERT_CHAT_ID="")
    assert r.returncode == 2
    assert spool_lines(env) == []


def test_an_http_error_is_not_a_delivery(env):
    """--fail is the whole difference between "the vendor answered" and "the alert
    left": without it curl exits zero on any 4xx or 5xx, the route counts as having
    delivered, and a spool line judged delivered is deleted. A vendor's refusal is this
    route failing — the next route, or the spool, is where the alert goes."""
    r = run(env, "hello")
    assert r.returncode == 0, r.stderr
    assert "--fail" in env["sent"].read_text()


# --- when nothing can carry it ---


def test_message_is_retained_when_no_route_answers(env):
    fail(env, "relay.invalid", "api.telegram.org")
    r = run(env, "the wire is down")
    assert r.returncode != 0
    assert len(spool_lines(env)) == 1
    assert "the wire is down" in env["spool"].read_text()


def test_retained_message_is_delivered_once_a_route_returns(env):
    fail(env, "relay.invalid", "api.telegram.org")
    run(env, "raised during the outage")
    env["calls"].write_text("")
    env["sent"].write_text("")

    fail(env)  # a route comes back
    r = run(env, "raised after it ended")
    assert r.returncode == 0, r.stderr

    body = payloads(env)
    assert "raised during the outage" in body, "the held alert goes out"
    assert "raised after it ended" in body, "and so does the new one"
    assert body.index("raised during the outage") < body.index("raised after it ended"), (
        "in the order they were raised — reordering an incident is worse than delaying it"
    )
    assert spool_lines(env) == [], "the spool is emptied by a successful drain"


def test_a_late_message_says_how_late_it_is(env):
    """A delayed alert read without its age is read as current, and sends the operator after
    a fault that has already ended."""
    fail(env, "relay.invalid", "api.telegram.org")
    run(env, "began at the start of the outage")

    # Age the record rather than sleeping through it.
    line = env["spool"].read_text().rstrip("\n")
    stamp, rest = line.split(" ", 1)
    env["spool"].write_text(f"{int(stamp) - 3600} {rest}\n")

    fail(env)
    r = run(env, "--drain")
    assert r.returncode == 0, r.stderr
    assert "delayed 60 min" in payloads(env)
    assert "began at the start of the outage" in payloads(env)


def test_the_spool_is_bounded(env):
    """A spool that grows without limit is a second fault: on a long outage it becomes the
    thing that fills the disk the gateway writes its database to."""
    fail(env, "relay.invalid", "api.telegram.org")
    for i in range(8):
        run(env, f"message {i}", ALERT_SPOOL_MAX=3)
    lines = spool_lines(env)
    assert len(lines) == 3
    assert "message 7" in lines[-1], "the newest is kept"
    assert not any("message 0" in ln for ln in lines), "the oldest is dropped"


# --- draining on its own ---


def test_drain_with_an_empty_spool_sends_nothing(env):
    r = run(env, "--drain")
    assert r.returncode == 0
    assert urls(env) == [], "the every-30s heartbeat must cost nothing when there is nothing to do"


def test_drain_leaves_the_spool_alone_when_no_route_answers(env):
    fail(env, "relay.invalid", "api.telegram.org")
    run(env, "kept")
    r = run(env, "--drain")
    assert r.returncode != 0
    assert len(spool_lines(env)) == 1, "a failed drain must not discard what it could not send"


def test_multiline_text_survives_the_spool(env):
    """systemd's notifier sends a traceback; a spool that flattens it loses the alert's point."""
    fail(env, "relay.invalid", "api.telegram.org")
    run(env, "line one\nline two\nline three")
    assert len(spool_lines(env)) == 1, "one record, however many lines the message has"

    fail(env)
    r = run(env, "--drain")
    assert r.returncode == 0, r.stderr
    assert spool_lines(env) == []


# --- more than one sender at once ---

# The house has several: the watchdogs raise, and the uplink watchdog drains every 30s. On
# 2026-12-08 two of them met and one alert arrived twice.
needs_flock = pytest.mark.skipif(shutil.which("flock") is None, reason="flock is Linux's")


def slow_curl(env, seconds=0.5):
    """The same fake curl, but a send takes long enough for another sender to arrive."""
    curl = env["bin"] / "curl"
    curl.write_text(curl.read_text().replace("#!/bin/sh\n", f"#!/bin/sh\nsleep {seconds}\n"))


def start(env, *args):
    e = dict(os.environ)
    e["PATH"] = f"{env['bin']}:{e['PATH']}"
    e.update(
        ALERT_BOT_TOKEN="TOK",
        ALERT_CHAT_ID="CHAT",
        ALERT_RELAY_BASE=RELAY,
        ALERT_ENV_FILE=str(env["tmp"] / "nonexistent.env"),
        ALERT_SPOOL=str(env["spool"]),
    )
    return subprocess.Popen(
        ["sh", str(SENDER), *args], env=e, stderr=subprocess.PIPE, text=True
    )


def finish(*procs):
    for p in procs:
        _, err = p.communicate(timeout=30)
        assert p.returncode == 0, err
        assert "No such file" not in err


@needs_flock
def test_a_drain_meeting_a_sender_does_not_send_twice(env):
    slow_curl(env)
    first = start(env, "alert one")
    time.sleep(0.2)
    finish(first, start(env, "--drain"))
    assert payloads(env).count("alert one") == 1
    assert spool_lines(env) == []


@needs_flock
def test_two_senders_at_once_deliver_each_alert_once(env):
    slow_curl(env)
    first = start(env, "alert one")
    time.sleep(0.2)
    finish(first, start(env, "alert two"))
    body = payloads(env)
    assert body.count("alert one") == 1
    assert body.count("alert two") == 1
    assert body.index("alert one") < body.index("alert two")
    assert spool_lines(env) == []


@needs_flock
def test_queueing_does_not_wait_for_the_network(env):
    slow_curl(env, 2)
    first = start(env, "alert one")
    time.sleep(0.3)
    second = start(env, "alert two")
    time.sleep(0.3)
    queued = env["spool"].read_text()
    finish(first, second)
    assert "alert two" in queued


def test_a_spool_that_cannot_be_written_does_not_swallow_the_alert(env):
    """The queue is the safety net, not the only way out: with nowhere to queue it, the
    alert is still sent, and if it cannot be sent either the caller is not told it left."""
    (env["tmp"] / "not-a-dir").write_text("")
    spool = env["tmp"] / "not-a-dir" / "spool"

    r = run(env, "hello", ALERT_SPOOL=spool)
    assert r.returncode == 0, r.stderr
    assert "hello" in payloads(env)

    fail(env, "relay.invalid", "api.telegram.org")
    r = run(env, "nowhere to go", ALERT_SPOOL=spool)
    assert r.returncode == 2
    assert "nowhere to go" in r.stderr
