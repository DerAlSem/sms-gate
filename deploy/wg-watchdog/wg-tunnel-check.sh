#!/usr/bin/env bash
# Is the tunnel carrying anything?
#
# `systemctl is-active wg-quick@wg-edge` answers a question nobody is asking. WireGuard has
# no connection to lose: the interface stays up whether or not the peer is there, so the unit
# reports active over a tunnel that moves nothing. That is the shape that has cost this
# project two changes already — a data session reporting `connected` over an interface with
# no address, and a background loop that died with its exception discarded — and it is the
# most likely way the only route into this host fails.
#
# So the test is reachability, not liveness. The peer's own address either answers or it does
# not, and nothing about that can be true while the tunnel is broken.
#
# Handshake age was the other candidate and is worse: it advances only on rekey, so it lags a
# working tunnel and reads as stale on an idle one. Reachability is the property; handshake
# age is a proxy for it.
set -u

PEER_ADDR="${PEER_ADDR:-10.10.10.1}"
UNIT="${UNIT:-wg-quick@wg-edge}"
STATE_FILE="${STATE_FILE:-/run/wg-tunnel-check.state}"
# Two minutes of silence before touching anything. A failover is ~90s of detection plus the
# tunnel dialling out from its new address, and restarting during that would interrupt a
# recovery already in progress.
FAILS_BEFORE_RESTART="${FAILS_BEFORE_RESTART:-2}"
# Restarting twice without success means the fault is not the kind a restart fixes.
ALERT_AFTER_RESTARTS="${ALERT_AFTER_RESTARTS:-2}"
PING_TIMEOUT="${PING_TIMEOUT:-5}"

log() { logger -t wg-tunnel-check "$*" 2>/dev/null || true; echo "wg-tunnel-check: $*" >&2; }

# Placeholders, because this file is published. Left unset the watchdog would ping an address
# nothing answers on, decide the tunnel is broken, and restart it every two minutes for ever —
# the monitor becoming the outage. So it refuses instead.
if [ "$PEER_ADDR" = "10.10.10.1" ]; then
    log "still configured with the example peer address — set PEER_ADDR and UNIT in the unit file"
    exit 2
fi

# Credentials and routes are the sender's business, not this script's. This one decides
# *whether* the tunnel is carrying and *when* that is worth saying out loud.

ALERT_SENDER="${ALERT_SENDER:-/usr/local/sbin/sms-gate-alert}"

# 2 is the sender's name for "misconfigured, nothing sent and nothing held". It reaches this
# script's exit status because with no credentials there is no channel left but the unit
# state — and the alert that could not leave here is the one saying the only route into this
# host is gone. Exit 1 below keeps its own meaning: the tunnel is down.
ALERT_RC=0

notify() {
    # Route order and retention live in one place — see deploy/alert-send.sh. They were
    # duplicated here and in two other scripts, which is how the relay came to be wired into
    # some of them and not others.
    [ -x "$ALERT_SENDER" ] || { log "no alert sender at $ALERT_SENDER; would have said: $1"; ALERT_RC=2; return 0; }
    "$ALERT_SENDER" "$1"
    rc=$?
    [ "$rc" -eq 0 ] && return 0
    if [ "$rc" -eq 2 ]; then
        log "ALERT NOT SENT NOR HELD: the alert sender has no credentials — fix ALERT_BOT_TOKEN/ALERT_CHAT_ID in its env file"
        ALERT_RC=2
    else
        log "alert held for later delivery"
    fi
}

fails=0
restarts=0
if [ -f "$STATE_FILE" ]; then
    # shellcheck disable=SC1090
    . "$STATE_FILE" 2>/dev/null || true
    fails="${fails:-0}"; restarts="${restarts:-0}"
fi
save_state() { printf 'fails=%s\nrestarts=%s\n' "$fails" "$restarts" > "$STATE_FILE" 2>/dev/null || true; }

if ping -c1 -W "$PING_TIMEOUT" "$PEER_ADDR" >/dev/null 2>&1; then
    if [ "$restarts" -ge "$ALERT_AFTER_RESTARTS" ]; then
        notify "$(printf '\U00002705 tunnel to %s is carrying again, after %s restart(s)' \
            "$PEER_ADDR" "$restarts")"
    fi
    [ "$fails" -gt 0 ] && log "carrying again after $fails silent check(s)"
    fails=0; restarts=0
    save_state
    exit "$ALERT_RC"
fi

fails=$((fails + 1))
log "peer $PEER_ADDR did not answer ($fails)"

if [ $(( fails % FAILS_BEFORE_RESTART )) -eq 0 ]; then
    restarts=$((restarts + 1))
    log "restarting $UNIT (attempt $restarts)"
    systemctl restart "$UNIT" >/dev/null 2>&1 || log "could not restart $UNIT"
    if [ "$restarts" -eq "$ALERT_AFTER_RESTARTS" ]; then
        # Said once, at the point the evidence stops being "a blip" and starts being "a fault
        # a restart does not fix". The gateway itself may be perfectly healthy — which is
        # exactly why this has to be said out loud.
        notify "$(printf '\U0001F534 tunnel to %s is not carrying\n%s\non %s\n%s restart(s) did not fix it — the gateway may be healthy and unreachable' \
            "$PEER_ADDR" "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$(hostname)" "$restarts")"
    fi
fi

save_state
# The tunnel being down stays exit 1; a misconfigured alerter is 2, so a reader of the unit
# state can tell "the thing it watches is broken" from "it could not say so".
[ "$ALERT_RC" -eq 2 ] && exit 2
exit 1
