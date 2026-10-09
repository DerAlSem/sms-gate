"""The reachability check's alert route, driven end to end with a fake curl.

The check watches the gateway from outside its failure domain, and its own alerts were the
last Telegram call in this repository with the vendor's address compiled in as the only
route. These pin the same rule every other caller already follows — the relay first, the
direct route as fallback — and pin the boundary the change must not cross: the probe's
verdict about the gateway may not become a verdict about the relay.
"""
import os
import subprocess
from pathlib import Path

CHECK = Path(__file__).resolve().parent.parent / "deploy" / "reachability" / "reachability-check.sh"

RELAY = "http://relay.invalid"
DIRECT = "https://api.telegram.org"
PROBE = "https://gw.test/docs"
MARKER = "SMS Gate"


def make_env(tmp_path, *, probe_code="200", probe_body=MARKER, notify_fails=()):
    """A fake curl on PATH: answers the probe with (body, code), records every URL and
    every argument list it is given, and fails for notify URLs containing any of
    `notify_fails`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "curl-calls"
    args = tmp_path / "curl-args"
    fail_list = tmp_path / "curl-fails"
    fail_list.write_text("".join(f"{b}\n" for b in notify_fails))
    (bin_dir / "curl").write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do case "$a" in http*) echo "$a" >> '
        f"{calls} ;; esac; done\n"
        f'echo "$*" >> {args}\n'
        f'for a in "$@"; do case "$a" in {PROBE}*) printf \'%s\\n%s\\n\' '
        f'"{probe_body}" "{probe_code}"; exit 0 ;; esac; done\n'
        f'while read -r bad; do [ -n "$bad" ] || continue\n'
        f'  for a in "$@"; do case "$a" in *"$bad"*) exit 7 ;; esac; done\n'
        f'done < {fail_list}\n'
        "exit 0\n"
    )
    (bin_dir / "curl").chmod(0o755)
    return bin_dir, calls, args


def run(bin_dir, tmp_path, **overrides):
    e = dict(os.environ)
    e["PATH"] = f"{bin_dir}:{e['PATH']}"
    e.update(
        URL=PROBE,
        HOSTNAME_CHECKED="gw.test",
        MARKER=MARKER,
        ALERT_BOT_TOKEN="TOK",
        ALERT_CHAT_ID="CHAT",
        ENV_FILE=str(tmp_path / "absent.env"),
        STATE_FILE=str(tmp_path / "state"),
        # One bad check is the outage, so the alert fires within a single run.
        FAIL_THRESHOLD="1",
    )
    e.pop("ALERT_RELAY_BASE", None)
    e.update({k: str(v) for k, v in overrides.items()})
    return subprocess.run(
        ["sh", str(CHECK)], env=e, capture_output=True, text=True, timeout=30
    )


def urls(calls):
    if not calls.exists():
        return []
    return calls.read_text().splitlines()


def test_the_alert_goes_through_the_relay_first(tmp_path):
    bin_dir, calls, _args = make_env(tmp_path, probe_code="000")
    r = run(bin_dir, tmp_path, ALERT_RELAY_BASE=RELAY)
    assert r.returncode == 1, "the gateway is unreachable — the check must fail"
    tried = urls(calls)
    assert tried[0] == PROBE
    assert tried[1] == f"{RELAY}/botTOK/sendMessage"
    assert DIRECT not in " ".join(tried), "the relay answered; direct is not tried"


def test_the_direct_route_covers_the_relay_being_down(tmp_path):
    bin_dir, calls, _args = make_env(tmp_path, probe_code="000", notify_fails=(RELAY,))
    r = run(bin_dir, tmp_path, ALERT_RELAY_BASE=RELAY)
    assert r.returncode == 1
    assert urls(calls)[1:] == [
        f"{RELAY}/botTOK/sendMessage",
        f"{DIRECT}/botTOK/sendMessage",
    ]


def test_without_a_relay_the_alert_goes_direct(tmp_path):
    bin_dir, calls, _args = make_env(tmp_path, probe_code="000")
    r = run(bin_dir, tmp_path)
    assert r.returncode == 1
    assert urls(calls)[1:] == [f"{DIRECT}/botTOK/sendMessage"]


def test_the_relay_base_is_read_from_the_env_file(tmp_path):
    env_file = tmp_path / "check.env"
    env_file.write_text("ALERT_RELAY_BASE=http://relay-from-file\n")
    bin_dir, calls, _args = make_env(tmp_path, probe_code="000")
    r = run(bin_dir, tmp_path, ENV_FILE=str(env_file))
    assert r.returncode == 1
    assert urls(calls)[1] == "http://relay-from-file/botTOK/sendMessage"


def test_a_healthy_gateway_exits_zero_and_says_nothing(tmp_path):
    bin_dir, calls, _args = make_env(tmp_path)
    r = run(bin_dir, tmp_path, ALERT_RELAY_BASE=RELAY)
    assert r.returncode == 0
    assert urls(calls) == [PROBE], "healthy means no alert traffic at all"


def test_a_dead_gateway_fails_the_check_with_the_relay_healthy(tmp_path):
    """The boundary this change must not cross: routing the alert through the relay may
    not turn the check into a probe of the relay. The gateway answering 200 without the
    application's marker is an outage, and the check still says so."""
    bin_dir, calls, _args = make_env(tmp_path, probe_body="front-end error page")
    r = run(bin_dir, tmp_path, ALERT_RELAY_BASE=RELAY)
    assert r.returncode == 1
    assert urls(calls)[0] == PROBE
    assert "answered by something other than the gateway" in r.stderr
