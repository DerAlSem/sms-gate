#!/usr/bin/env bash
# Tests for deploy/wg-watchdog/wg-tunnel-check.sh — its exit status is part of its report.
#
# Exit 1 has always meant "the tunnel is not carrying". SG-2 5.2 adds exit 2: the alert
# about the tunnel could not leave either, because the alert sender is misconfigured —
# nothing sent, nothing held. A reader of the unit state must be able to tell the two
# apart, which is the whole reason the codes are distinct.
set -u
SCRIPT="$(cd "$(dirname "$0")/.." && pwd)/deploy/wg-watchdog/wg-tunnel-check.sh"
PASSED=0
fail() { echo "FAIL: $1"; exit 1; }
ok() { PASSED=$((PASSED + 1)); }

SANDBOX=$(mktemp -d)
BIN="$SANDBOX/bin"
mkdir -p "$BIN"

# ping: PING_RESULT=0 means the peer answers.
printf '#!/usr/bin/env bash\nexit "${PING_RESULT:-0}"\n' > "$BIN/ping"
# systemctl restart must succeed; logger absorbs what log() hands it.
printf '#!/usr/bin/env bash\nexit 0\n' > "$BIN/systemctl"
printf '#!/usr/bin/env bash\nexit 0\n' > "$BIN/logger"
# The alert sender: ALERTER_RC is its verdict (0 sent, 1 held, 2 misconfigured).
printf '#!/usr/bin/env bash\nexit "${ALERTER_RC:-0}"\n' > "$BIN/alerter"
chmod +x "$BIN"/*

# Every knob the real unit file would set, pointed at the sandbox. The caller picks
# STATE per case, so one check cannot inherit another's counters.
run() {
    PATH="$BIN:$PATH" PEER_ADDR=192.0.2.1 UNIT=wg-quick@wg-edge \
    STATE_FILE="${STATE:?set STATE before run}" ALERT_SENDER="$BIN/alerter" \
    FAILS_BEFORE_RESTART=1 ALERT_AFTER_RESTARTS=1 \
    bash "$SCRIPT" 2>&1
}

# 1. Carrying, nothing to say: exit 0.
STATE="$SANDBOX/s1"
out=$(run); rc=$?
[ "$rc" -eq 0 ] || fail "a carrying tunnel exits 0 (got $rc: $out)"
ok

# 2. Not carrying + the sender misconfigured: exit 2 — the fault that ate the alert is
#    not allowed to wear the tunnel's own failure code, nor success.
STATE="$SANDBOX/s2"
out=$(PING_RESULT=1 ALERTER_RC=2 run); rc=$?
[ "$rc" -eq 2 ] || fail "down + no credentials must exit 2 (got $rc)"
echo "$out" | grep -q "no credentials" || fail "the log must name the fault"
ok

# 3. Not carrying + the sender held the alert: still exit 1 — the tunnel being down is
#    the truth, and the spool has the message.
STATE="$SANDBOX/s3"
out=$(PING_RESULT=1 ALERTER_RC=1 run); rc=$?
[ "$rc" -eq 1 ] || fail "down with a held alert stays exit 1 (got $rc)"
echo "$out" | grep -q "held for later delivery" || fail "held must still be said"
ok

# 4. Carrying again after restarts had been alerted + the sender misconfigured: the
#    recovery alert could not leave either, and the good news must not read as all-well.
STATE="$SANDBOX/s4"
printf 'fails=1\nrestarts=1\n' > "$STATE"
out=$(ALERTER_RC=2 run); rc=$?
[ "$rc" -eq 2 ] || fail "an undeliverable recovery alert must exit 2 (got $rc)"
ok

rm -rf "$SANDBOX"
echo "PASS ($PASSED assertions)"
