#!/bin/sh
# Is the far-end relay still carrying traffic to Telegram?
#
# The relay only matters on the day the wire drops, and until that day nothing tests it:
# every caller tries it first, but on a quiet gateway "first" is rare, and while the wire
# is up the direct route answers anyway. A relay that has been dead for months has no
# symptom — the first witness would be the outage during which nothing could be reported,
# which is the one occasion when the discovery is useless. This probe is the witness that
# arrives early.
#
# What "carrying" means here, precisely: a request through the relay is answered BY THE
# VENDOR. The probe calls getMe with a deliberately invalid token, and only Telegram's own
# "that is not a token" — 401 — passes. A 502 is the relay's nginx saying it cannot reach
# Telegram: the relay being exactly as dead as this probe exists to detect. Anything else
# — a timeout, a refused connection, a 200 that something other than the vendor produced —
# is also a failure: a probe satisfied by any answer at all is a probe of the relay's
# nginx, not of the route.
#
# No name is resolved at the house. The home router intercepts DNS on the wired link and
# answers Telegram's names with its own proxy address, so a name-based probe would measure
# the router and pass while the relay is dead. The relay is addressed by its tunnel
# address, and a configured name is refused rather than resolved.
#
# No message is ever sent: an invalid token cannot send one, and an alerting path proved
# by sending alerts is a path that alerts about itself.
set -u

RELAY_ADDR="${RELAY_ADDR:-}"
ENV_FILE="${RELAY_PROBE_ENV_FILE:-/etc/relay-probe.env}"
STATE_FILE="${RELAY_PROBE_STATE_FILE:-/run/relay-probe.state}"
ALERT_SENDER="${ALERT_SENDER:-/usr/local/sbin/sms-gate-alert}"
TIMEOUT="${RELAY_PROBE_TIMEOUT:-20}"
# Two in a row before shouting: an nginx reload is one bad check, not an outage.
FAIL_THRESHOLD="${RELAY_PROBE_FAIL_THRESHOLD:-2}"
# While it stays broken, remind rather than repeat — at a 5-minute cadence this is hourly.
REMIND_EVERY="${RELAY_PROBE_REMIND_EVERY:-12}"

read_env() { grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -n1 | cut -d= -f2-; }
RELAY_ADDR="${RELAY_ADDR:-$(read_env RELAY_ADDR)}"

log() { logger -t relay-probe "$*" 2>/dev/null || true; echo "relay-probe: $*" >&2; }

if [ -n "$RELAY_ADDR" ]; then
    host="${RELAY_ADDR#http://}"
    host="${host#https://}"
    host="${host%%/*}"
    # Brackets first, so an IPv6 literal survives the letters-only test below.
    host="${host#[}"
    host="${host%]}"
    case "$host" in
        *[!0-9.:a-fA-F]*)
            log "RELAY_ADDR must be an address, not a name ($RELAY_ADDR) — a name here is resolved by the router's DNS interception, and the probe would measure the router instead of the relay"
            exit 2 ;;
    esac
fi
[ -n "$RELAY_ADDR" ] || { log "no relay address configured — set RELAY_ADDR (e.g. the tunnel far end, http://10.10.10.1) in the unit or $ENV_FILE"; exit 2; }

# Not a credential, deliberately: the point of the token is to be refused by the vendor.
PROBE_TOKEN="0000000000:relay-probe-not-a-token"

fails=0
alerted=0
if [ -f "$STATE_FILE" ]; then
    # shellcheck disable=SC1090
    . "$STATE_FILE" 2>/dev/null || true
    fails="${fails:-0}"
    alerted="${alerted:-0}"
fi
save_state() { printf 'fails=%s\nalerted=%s\n' "$fails" "$alerted" > "$STATE_FILE" 2>/dev/null || true; }

# 2 is the sender's name for "misconfigured, nothing sent and nothing held" — the same
# discrimination every caller makes — and it reaches this script's exit status, because
# a dead relay nobody can be told about is two faults and the unit state carries both.
ALERT_RC=0

alert() {
    [ -x "$ALERT_SENDER" ] || { log "no alert sender at $ALERT_SENDER; would have said: $1"; ALERT_RC=2; return 0; }
    "$ALERT_SENDER" "$1"
    rc=$?
    [ "$rc" -eq 0 ] && return 0
    if [ "$rc" -eq 2 ]; then
        log "ALERT NOT SENT NOR HELD: the alert sender has no credentials — fix ALERT_BOT_TOKEN/ALERT_CHAT_ID in its env file"
        ALERT_RC=2
    else
        log "could not raise the relay alert (the sender's spool holds it)"
    fi
}

code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$TIMEOUT" \
    "${RELAY_ADDR%/}/bot${PROBE_TOKEN}/getMe" 2>/dev/null) || code=""

if [ "$code" = "401" ]; then
    if [ "$alerted" -eq 1 ]; then
        alert "✅ the Telegram relay at ${RELAY_ADDR} is carrying again (probe saw the vendor's own 401)"
        log "carrying again after $fails bad check(s)"
    fi
    fails=0
    alerted=0
    save_state
    exit "$ALERT_RC"
fi

fails=$((fails + 1))
log "not carrying ($fails/$FAIL_THRESHOLD): got ${code:-no response at all}"
if [ "$fails" -ge "$FAIL_THRESHOLD" ]; then
    if [ "$alerted" -eq 0 ]; then
        alerted=1
        alert "🔴 the Telegram relay at ${RELAY_ADDR} is not carrying (probe got ${code:-no response}) — during a wired outage nothing could be reported"
    # The guard, because an operator's zero here would otherwise kill the shell mid-run
    # — after the counters moved, before the state file caught up — and dash exits on a
    # division by zero rather than erroring one expression.
    elif [ "$REMIND_EVERY" -gt 0 ] && [ $(( (fails - FAIL_THRESHOLD) % REMIND_EVERY )) -eq 0 ]; then
        alert "🔴 the Telegram relay at ${RELAY_ADDR} is still not carrying after $fails checks"
    fi
fi
save_state
[ "$ALERT_RC" -eq 2 ] && exit 2
exit 1
