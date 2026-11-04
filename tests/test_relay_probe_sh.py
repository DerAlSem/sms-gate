"""The relay probe, driven end to end with a fake curl and a fake alert sender.

The probe exists because a dead relay has no symptom until the outage it exists for, and
its whole value is in two distinctions: an answer from the vendor (401) versus an answer
from the relay's own nginx (502), and an address versus a name. These tests hold both
distinctions, and the once-per-outage shape of the alert.
"""
import os
import subprocess
from pathlib import Path

PROBE = Path(__file__).resolve().parent.parent / "deploy" / "relay-probe" / "relay-probe.sh"

RELAY = "http://10.10.10.1"


def make_env(tmp_path, *, code="401", no_response=False, alerter_rc=0):
    """A fake curl answering the probe with `code` (or nothing at all) and a fake alert
    sender recording what it was asked to say and exiting `alerter_rc`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    curl_calls = tmp_path / "curl-calls"
    alerts = tmp_path / "alerts"
    if no_response:
        curl_body = "exit 7\n"
    else:
        curl_body = f'printf \'%s\\n\' "{code}"\n'
    (bin_dir / "curl").write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do case "$a" in http*) echo "$a" >> {curl_calls} ;; esac; done\n'
        f"{curl_body}"
    )
    (bin_dir / "curl").chmod(0o755)
    (bin_dir / "alerter").write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> {alerts}\n'
        f"exit {alerter_rc}\n"
    )
    (bin_dir / "alerter").chmod(0o755)
    return bin_dir, curl_calls, alerts


def run(bin_dir, tmp_path, **overrides):
    e = dict(os.environ)
    e["PATH"] = f"{bin_dir}:{e['PATH']}"
    e.update(
        RELAY_ADDR=RELAY,
        RELAY_PROBE_ENV_FILE=str(tmp_path / "absent.env"),
        RELAY_PROBE_STATE_FILE=str(tmp_path / "state"),
        ALERT_SENDER=str(bin_dir / "alerter"),
    )
    e.update({k: str(v) for k, v in overrides.items()})
    return subprocess.run(
        ["sh", str(PROBE)], env=e, capture_output=True, text=True, timeout=30
    )


def lines(path):
    if not path.exists():
        return []
    return [l for l in path.read_text().splitlines() if l.strip()]


def test_the_vendors_own_401_passes(tmp_path):
    bin_dir, curl_calls, alerts = make_env(tmp_path, code="401")
    r = run(bin_dir, tmp_path)
    assert r.returncode == 0
    assert lines(alerts) == []
    # The probe hit the relay by address, invalid token, read-only method.
    assert lines(curl_calls) == [f"{RELAY}/bot0000000000:relay-probe-not-a-token/getMe"]


def test_a_502_from_the_relays_nginx_fails(tmp_path):
    """The relay answering for itself is the exact failure the probe exists to detect:
    nginx is up, the route to the vendor is not."""
    bin_dir, _, alerts = make_env(tmp_path, code="502")
    r = run(bin_dir, tmp_path)
    assert r.returncode == 1
    assert lines(alerts) == [], "one bad check is not an outage"


def test_no_response_at_all_fails(tmp_path):
    bin_dir, _, _ = make_env(tmp_path, no_response=True)
    assert run(bin_dir, tmp_path).returncode == 1


def test_a_200_is_not_a_pass(tmp_path):
    """Something answered and it was not the vendor's refusal of a bad token — a probe
    satisfied by any answer at all is a probe of the relay's nginx, not of the route."""
    bin_dir, _, _ = make_env(tmp_path, code="200")
    assert run(bin_dir, tmp_path).returncode == 1


def test_the_alert_fires_once_per_outage(tmp_path):
    bin_dir, _, alerts = make_env(tmp_path, code="502")
    assert run(bin_dir, tmp_path).returncode == 1          # 1/2 — not yet
    assert run(bin_dir, tmp_path).returncode == 1          # 2/2 — the outage
    assert len(lines(alerts)) == 1
    assert "not carrying" in lines(alerts)[0]
    for _ in range(5):
        run(bin_dir, tmp_path)                              # still broken
    assert len(lines(alerts)) == 1, "one line per outage, not per check"


def test_recovery_is_announced_after_an_alert(tmp_path):
    bin_dir, _, alerts = make_env(tmp_path, code="502")
    run(bin_dir, tmp_path)
    run(bin_dir, tmp_path)
    assert len(lines(alerts)) == 1

    bin_dir, _, _ = make_env(tmp_path, code="401")
    r = run(bin_dir, tmp_path)
    assert r.returncode == 0
    # The recovery line went out through the ordinary alert path.
    (bin_dir / "alerter")  # the fake still records to the same file
    assert len(lines(alerts)) == 2
    assert "carrying again" in lines(alerts)[1]


def test_a_configured_name_is_refused_not_resolved(tmp_path):
    """A name here would be resolved by the router's DNS interception, and the probe
    would measure the router instead of the relay — passing while the relay is dead."""
    bin_dir, curl_calls, _ = make_env(tmp_path, code="401")
    e = dict(os.environ)
    e["PATH"] = f"{bin_dir}:{e['PATH']}"
    e.update(
        RELAY_ADDR="http://relay.example.com",
        RELAY_PROBE_ENV_FILE=str(tmp_path / "absent.env"),
        RELAY_PROBE_STATE_FILE=str(tmp_path / "state"),
        ALERT_SENDER=str(bin_dir / "alerter"),
    )
    r = subprocess.run(["sh", str(PROBE)], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2
    assert "address, not a name" in r.stderr
    assert lines(curl_calls) == [], "nothing was asked of anything"


def test_no_relay_configured_is_a_visible_fault(tmp_path):
    bin_dir, _, _ = make_env(tmp_path, code="401")
    e = dict(os.environ)
    e["PATH"] = f"{bin_dir}:{e['PATH']}"
    e.update(
        RELAY_ADDR="",
        RELAY_PROBE_ENV_FILE=str(tmp_path / "absent.env"),
        RELAY_PROBE_STATE_FILE=str(tmp_path / "state"),
        ALERT_SENDER=str(bin_dir / "alerter"),
    )
    r = subprocess.run(["sh", str(PROBE)], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2
    assert "no relay address" in r.stderr


def test_a_misconfigured_sender_names_the_fault_and_fails_the_unit(tmp_path):
    """A dead relay nobody can be told about is two faults, and the unit state carries
    both: the sender's exit 2 reaches the probe's own exit, and the journal does not say
    the alert was held when nothing is held."""
    bin_dir, _, alerts = make_env(tmp_path, code="502", alerter_rc=2)
    assert run(bin_dir, tmp_path).returncode == 1        # 1/2 — not yet the outage
    r = run(bin_dir, tmp_path)                           # 2/2 — the alert cannot leave
    assert r.returncode == 2
    assert "no credentials" in r.stderr
    assert "held" not in r.stderr
    assert len(lines(alerts)) == 1, "the sender was asked; it is its exit that tells the truth"


def test_a_recovery_alert_that_cannot_leave_still_fails_the_unit(tmp_path):
    bin_dir, _, _ = make_env(tmp_path, code="502")
    run(bin_dir, tmp_path)
    run(bin_dir, tmp_path)                               # outage alerted, state seeded
    bin_dir, _, _ = make_env(tmp_path, code="401", alerter_rc=2)
    r = run(bin_dir, tmp_path)                           # carrying again, alerter broken
    assert r.returncode == 2


def test_a_zero_remind_interval_neither_kills_nor_spams(tmp_path):
    """REMIND_EVERY=0 would turn the reminder modulo into a division by zero, which
    kills /bin/sh (dash) mid-run — after the counters moved, before the state file
    caught up. Guarded: the probe keeps running, keeps failing honestly, keeps quiet."""
    bin_dir, _, alerts = make_env(tmp_path, code="502")
    for i in range(4):
        r = run(bin_dir, tmp_path, RELAY_PROBE_REMIND_EVERY=0)
        assert r.returncode == 1, f"run {i + 1}: {r.stderr}"
    assert len(lines(alerts)) == 1
