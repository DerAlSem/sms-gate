"""Run the tunnel check's shell test as part of the suite.

Same reason as the notifier's smoke wrapper: a shell test outside the suite is
documentation with a shebang — it goes on passing while the thing it covers drifts. The
exit codes this pins are load-bearing for SG-2 5.2: 1 says the tunnel is down, 2 says the
alert about it could not leave, and conflating them (or swallowing the 2) is what makes a
broken alerter invisible at exactly the moment it has something to say.
"""
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "test_wg_tunnel_check.sh"


def test_wg_tunnel_check_smoke():
    r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PASS" in r.stdout
