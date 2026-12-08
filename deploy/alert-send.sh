#!/bin/sh
#
# The one place an alert leaves this host from.
#
# Usage:  sms-gate-alert "text"      raise an alert
#         sms-gate-alert --drain     deliver anything held, send nothing new
#
# Why one place. Three scripts raise alerts here — the uplink watchdog, the tunnel watchdog and
# the systemd notifier — and each carried its own copy of the delivery path. When the relay was
# added, it reached two of them. The third was the uplink watchdog, whose failover alert was the
# one that had actually been lost, and it kept posting directly for months while the README and
# a ticked spec task both said otherwise. Copies do not drift evenly; they drift in whichever
# one nobody remembers.
#
# Two routes, in this order:
#   the relay at the far end   reached over the tunnel, works on either uplink
#   api.telegram.org           direct, blocked by the carrier the backup uplink runs on
#
# Relay first is deliberate. It is the route that survives the outage the alert is about, so it
# should be the one ordinary traffic exercises rather than the one first tried during a fault.
#
# And when neither answers, the alert is held rather than logged and lost. That is the case the
# whole thing is for: an alert raised while nothing can carry it is exactly the alert worth
# keeping, because it is the one saying the outage began.

set -u

SPOOL="${ALERT_SPOOL:-/var/lib/sms-gate/alert-spool}"
SPOOL_MAX="${ALERT_SPOOL_MAX:-50}"
ENV_FILE="${ALERT_ENV_FILE:-/opt/sms-gate/.env}"
AGE_NOTE_AFTER=60
LOCK_WAIT="${ALERT_LOCK_WAIT:-90}"

log() { logger -t sms-gate-alert "$*" 2>/dev/null || true; echo "sms-gate-alert: $*" >&2; }

# grep, not source: tolerant of a malformed file, which is the failure that started the
# alerting work in the first place.
read_env() { grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -n1 | cut -d= -f2-; }

TOKEN="${ALERT_BOT_TOKEN:-$(read_env ALERT_BOT_TOKEN)}"
CHAT="${ALERT_CHAT_ID:-$(read_env ALERT_CHAT_ID)}"
RELAY="${ALERT_RELAY_BASE:-$(read_env ALERT_RELAY_BASE)}"

# The spool keeps one record per line so it can be read by a person during an incident, which
# is when someone will want to know what was held. Newlines are escaped rather than the record
# encoded, for the same reason.
# The join is awk, not sed's `:a;N;$!ba`: BSD sed quits without printing when `N` runs on the
# last line, so a one-line alert encoded to nothing there, while GNU sed printed it.
encode() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' | awk 'NR > 1 { printf "\\n" } { printf "%s", $0 }'; }
decode() { printf '%s' "$1" | sed -e 's/\\n/\n/g' -e 's/\\\\/\\/g'; }

# --fail, because an HTTP error is an answer, not a delivery: without it a 4xx or 5xx
# exits zero, the route is counted as having delivered, and — far worse than a lost race —
# a spool line judged delivered is deleted. A vendor's "no such chat" is this route
# failing, and the next route or the spool is where the alert goes.
send_via() {
    curl -sS --fail --max-time 15 "${1}/bot${TOKEN}/sendMessage" \
        --data-urlencode "chat_id=${CHAT}" \
        --data-urlencode "text=${2}" >/dev/null 2>&1
}

deliver() {
    for base in "${RELAY%/}" "https://api.telegram.org"; do
        [ -n "$base" ] || continue
        if send_via "$base" "$1"; then
            return 0
        fi
    done
    return 1
}

# Several senders run at once — the watchdogs raise, the uplink watchdog drains every 30s —
# and on 2026-12-08 two met and delivered one alert twice. Two locks, because the two things
# they guard take very different time: the file (fd 8, held for a write) and the delivering
# (fd 9, held across the network). Queueing therefore never waits on a send.
# Without flock, or with a spool nobody here can write, the sender runs unlocked rather than
# not at all: a duplicate is a smaller fault than silence.
locking=0
open_locks() {
    command -v flock >/dev/null 2>&1 || return 0
    mkdir -p "$(dirname "$SPOOL")" 2>/dev/null || true
    ( : >> "$SPOOL.lock" && : >> "$SPOOL.drain" ) 2>/dev/null || return 0
    exec 8>> "$SPOOL.lock" 9>> "$SPOOL.drain"
    locking=1
}
spool_lock()   { [ "$locking" = 0 ] || flock 8; }
spool_unlock() { [ "$locking" = 0 ] || flock -u 8; }

append() {
    printf '%s %s\n' "$(date +%s)" "$(encode "$1")" >> "$SPOOL" 2>/dev/null || return 1
    # Bounded, because a spool that grows without limit is a second fault: on a long outage it
    # becomes the thing that fills the disk the gateway keeps its database on.
    if [ "$(wc -l < "$SPOOL" 2>/dev/null || echo 0)" -gt "$SPOOL_MAX" ]; then
        tail -n "$SPOOL_MAX" "$SPOOL" > "$SPOOL.trim" 2>/dev/null && mv "$SPOOL.trim" "$SPOOL"
    fi
    return 0
}

hold() {
    mkdir -p "$(dirname "$SPOOL")" 2>/dev/null || true
    spool_lock
    rc=0
    append "$1" || rc=1
    spool_unlock
    return "$rc"
}

# Takes the delivered record off the head of the file as it is *now*: others may have queued
# behind it meanwhile. A head that is no longer this record was trimmed away, and there is
# nothing to remove. Failing to rewrite stops the drain — otherwise the same record would be
# sent for as long as the disk stayed full.
forget() {
    spool_lock
    rc=0
    if [ "$(head -n 1 "$SPOOL")" = "$1" ]; then
        { tail -n +2 "$SPOOL" > "$SPOOL.next" && mv "$SPOOL.next" "$SPOOL"; } || rc=1
    fi
    spool_unlock
    return "$rc"
}

# Stamped with its age, because a late alert read without one is read as current — and sends
# the operator after a fault that has already ended.
with_age() {
    age=$(( $(date +%s) - $1 ))
    [ "$age" -lt "$AGE_NOTE_AFTER" ] && { printf '%s' "$2"; return; }
    printf '\342\217\263 delayed %s min (raised %s)\n\n%s' \
        "$(( age / 60 ))" "$(date -d "@$1" '+%Y-%m-%d %H:%M:%S %Z' 2>/dev/null || echo "$1")" "$2"
}

# One record at a time from the head, stopping at the first that will not go: the rest are
# newer, and reordering an incident is worse than delaying it.
drain() {
    while [ -s "$SPOOL" ]; do
        spool_lock
        line=$(head -n 1 "$SPOOL")
        spool_unlock
        if [ -n "$line" ]; then
            stamp=${line%% *}
            body=$(decode "${line#* }")
            deliver "$(with_age "$stamp" "$body")" || return 1
        fi
        forget "$line" || return 1
    done
    return 0
}

if [ "${1:-}" = "--drain" ]; then
    open_locks
    # Someone is already delivering; the heartbeat has nothing to add.
    [ "$locking" = 0 ] || flock -n 9 || exit 0
    drain
    exit $?
fi

TEXT="${1:-}"
[ -n "$TEXT" ] || { log "nothing to send"; exit 0; }

# No credentials means nobody to deliver to later either, so this is not held. It is a
# fault of this gateway's own configuration, and exiting zero here told systemd the alert
# was delivered — the shape observed three times on 19–20 August 2026, each time losing
# the alert it was given. Exit 2 is the callers' name for "the alerting is misconfigured":
# distinct from 1, which means a delivery was attempted and could not get out (and was
# held). The text stays in the log — on the day this fires, it is the only copy.
if [ -z "$TOKEN" ] || [ -z "$CHAT" ]; then
    log "no alert credentials — fix ALERT_BOT_TOKEN/ALERT_CHAT_ID; would have said: $TEXT"
    exit 2
fi

# Held first and delivered from the spool, so the ordinary path and the recovery path are the
# same code. Anything already waiting goes out ahead of this, in the order it was raised.
open_locks
if ! hold "$TEXT"; then
    # Nowhere to keep it, so this is the only attempt it gets.
    deliver "$TEXT" && exit 0
    log "could not queue or send; would have said: $TEXT"
    exit 2
fi
# Wait for whoever is delivering, then look again: they may have finished just before this
# record landed. Giving up leaves it queued, which is what exit 1 means.
[ "$locking" = 0 ] || flock -w "$LOCK_WAIT" 9 || exit 1
drain
exit $?
