#!/usr/bin/env bash
# wwan-backup — backup internet channel via Quectel EM06 (QMI, /dev/cdc-wdm0).
#
# Data flows through qmi_wwan (wwan0) and does NOT touch AT ports ttyUSB2/3, which
# are used by sms-gate. ModemManager is intentionally not used — it interferes with AT ports.
#
# Design: the data session is kept up at all times with a standby default route
# (metric 700). Watchdog pings the outside world every 30s strictly via the primary
# interface (enp2s0); after FAIL_THRESHOLD consecutive failures it inserts a default via
# wwan0 at metric 50 (overrides the primary metric 100) and switches DNS; after
# OK_THRESHOLD consecutive successes — restores everything back.
#
# Subcommands: up | down | watchdog | status
set -u

# --- config (can be overridden in /etc/default/wwan-backup) -------------------
# `${VAR:-default}` so a test can point the script at a sandbox without a root-owned
# /etc file. /etc/default is sourced afterwards and still wins over both, so the
# deployed behaviour is unchanged.
DEVICE="${DEVICE:-/dev/cdc-wdm0}"
IFACE="${IFACE:-wwan0}"
# Empty means "use the modem's default profile", which is the form that works from a
# cold start. Set it only to override the profile — see APN_OVERRIDE below.
APN_OVERRIDE="${APN_OVERRIDE:-}"
MAIN_IFACE="${MAIN_IFACE:-enp2s0}"
BACKUP_METRIC="${BACKUP_METRIC:-700}"    # standby route in normal mode (ignored by the kernel)
FAILOVER_METRIC="${FAILOVER_METRIC:-50}" # overrides the primary (metric 100) during failover
PING_TARGETS="${PING_TARGETS:-1.1.1.1 8.8.8.8}"
FAIL_THRESHOLD="${FAIL_THRESHOLD:-3}"    # consecutive failures before switching (3 x 30s = ~1.5 min)
OK_THRESHOLD="${OK_THRESHOLD:-3}"        # consecutive successes before restoring
# How many consecutive failed session attempts before the uplink stops retrying on its
# normal schedule and tells the operator. Unbounded retrying is what exhausted the
# modem's QMI client pool on 2026-07-29 and turned a recoverable outage into one that
# needed the modem rebooted.
MAX_SESSION_FAILS="${MAX_SESSION_FAILS:-10}"
# How many consecutive *timeouts* — never refusals — before access to the device is
# renewed, proxy included. A refusal is the network answering; reacting to it by
# killing a process we do not own would make an ordinary carrier outage escalate.
STALE_AFTER_TIMEOUTS="${STALE_AFTER_TIMEOUTS:-3}"
MAX_RENEWALS="${MAX_RENEWALS:-2}"        # renewal is bounded like any other retry
# Once given up, still probe this often (in watchdog passes) so a channel that could
# recover is not stopped forever — ~10 min at the 30s cadence.
SLOW_RETRY_EVERY="${SLOW_RETRY_EVERY:-20}"
STATE_DIR="${STATE_DIR:-/run/wwan-backup}"
ENV_FILE="${ENV_FILE:-/opt/sms-gate/.env}"  # ALERT_BOT_TOKEN/ALERT_CHAT_ID for notifications
SRC_TABLE="${SRC_TABLE:-100}"            # routing table for reply traffic sourced from enp2s0
SYS_NET="${SYS_NET:-/sys/class/net}"     # overridable so the interface check is testable
QMI_PROXY_PATTERN="${QMI_PROXY_PATTERN:-/usr/libexec/qmi-proxy}"
# ------------------------------------------------------------------------------
[ -f /etc/default/wwan-backup ] && . /etc/default/wwan-backup

log() { logger -t wwan-backup "$*"; echo "wwan-backup: $*" >&2; }

read_env() { grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -n1 | cut -d= -f2-; }

ALERT_SENDER="${ALERT_SENDER:-/usr/local/sbin/sms-gate-alert}"

# 2 is the sender's name for "misconfigured, nothing sent and nothing held". It has to reach
# this script's own exit status: the alert that could not leave is usually the one saying the
# uplink failed, and with no credentials there is no channel left but the unit state — which
# only reads a non-zero exit. 0 means every alert either left or is held on disk.
ALERT_RC=0

alert() {
    # Route order, retention and the age stamp all live in one place now — see
    # deploy/alert-send.sh. They used to live here as well, and in the tunnel watchdog, and in
    # the systemd notifier; when the relay was added it reached two of the three, and the one
    # it missed was this one, whose failover alert was the message actually being lost.
    #
    # The retry loop that used to be here is gone rather than kept. It existed because a
    # failover alert is raised the instant the route changes, before WireGuard has handshaked
    # from the new source address — but three sleeps cover ninety seconds, and the spool plus
    # the drain on every watchdog tick covers an outage of any length.
    [ -x "$ALERT_SENDER" ] || { log "no alert sender at $ALERT_SENDER; would have said: $*"; ALERT_RC=2; return 0; }
    "$ALERT_SENDER" "📡 $(hostname): $*"
    rc=$?
    [ "$rc" -eq 0 ] && return 0
    if [ "$rc" -eq 2 ]; then
        log "ALERT NOT SENT NOR HELD: the alert sender has no credentials — fix ALERT_BOT_TOKEN/ALERT_CHAT_ID in its env file"
        ALERT_RC=2
    else
        log "alert held for later delivery (default: $(ip route show default | head -1))"
    fi
}

# Names the netdev the qmi_wwan driver actually created, because the usual reason $IFACE is
# absent is that systemd called it something else (wwp0s20f0u4i4 after the 26.04 upgrade,
# 2026-10-04) and the fix is a rename rule, not a modem restart. Empty when none exists.
qmi_netdevs() {
    local d
    for d in "$SYS_NET"/*; do
        [ "$(basename "$(readlink -f "$d/device/driver" 2>/dev/null)")" = qmi_wwan ] \
            && basename "$d"
    done
}

iface_missing_hint() {
    local found
    found=$(qmi_netdevs | tr '\n' ' ')
    if [ -n "$found" ]; then
        echo "$IFACE not present, but qmi_wwan created: ${found% } — the name is not pinned (see deploy/wwan-backup/10-wwan0.link)"
    else
        echo "$IFACE not present and no qmi_wwan netdev exists — the modem has not re-enumerated"
    fi
}

mask2prefix() {
    # 255.255.255.252 -> 30
    local x bits=0 IFS=.
    for x in $1; do
        case "$x" in
            255) bits=$((bits+8));;
            254) bits=$((bits+7));;
            252) bits=$((bits+6));;
            248) bits=$((bits+5));;
            240) bits=$((bits+4));;
            224) bits=$((bits+3));;
            192) bits=$((bits+2));;
            128) bits=$((bits+1));;
            0) ;;
        esac
    done
    echo "$bits"
}

qmi() { qmicli -p -d "$DEVICE" "$@"; }

# How the last QMI request ended: ok | refused | timeout.
#
# The distinction is the safeguard that keeps recovery from becoming the next incident.
# A refusal (`no-service`, `CallFailed`) is the modem answering: the stack is healthy and
# the network has said no. A timeout is the stack not answering, which is what a
# descriptor pointing at a replaced device looks like from outside. Reacting to a refusal
# by renewing access would mean any carrier-side outage — the very condition this channel
# exists for — sends us into killing a process we do not own.
# Recorded in a file rather than a variable: every caller reads a QMI reply through
# `$(...)`, which is a subshell, so an exported variable would never reach the code that
# has to act on the distinction.
qmi_run() {
    local out rc status
    out=$(qmi "$@" 2>&1); rc=$?
    if [ "$rc" -eq 0 ]; then
        status=ok
    elif printf '%s' "$out" | grep -qi "timed out"; then
        status=timeout
    else
        status=refused
    fi
    printf '%s' "$status" > "$STATE_DIR/.qmi_status" 2>/dev/null || true
    printf '%s\n' "$out"
    return "$rc"
}

qmi_last_status() { cat "$STATE_DIR/.qmi_status" 2>/dev/null || echo ok; }

# One client, acquired once and reused.
#
# `--client-no-release-cid` is deliberate — a later teardown has to address the session it
# started — but the id is only ever printed by a *successful* reply. So a script that
# learns its client only from success acquires a fresh one on every failure and can never
# name what it leaked: 131 refused attempts consumed ~150 of the modem's finite pool until
# every WDS request timed out and only rebooting the modem cleared it. Allocating the
# client explicitly, up front, is what makes "release it on failure" unnecessary.
# The modem's own default profile number.
#
# `--wds-start-network` requires an argument (qmicli 1.35.2: `["key=value,..."]`, allowed
# keys apn, 3gpp-profile, ip-type, ...), so "use the default profile" has to be asked for
# explicitly, by number. Passing the flag bare is a parse error — and passing it bare with
# another flag behind it is worse, because that flag is swallowed as the value and the
# request silently becomes something nobody wrote.
default_profile() {
    local out n
    out=$(qmi_run --wds-get-default-profile-number=3gpp) || return 1
    n=$(awk -F"'" '/Default profile number:/ {print $2}' <<<"$out")
    [ -n "$n" ] || return 1
    printf '%s' "$n"
}

ensure_client() {
    local cid out
    cid=$(cat "$STATE_DIR/cid" 2>/dev/null || true)
    [ -n "$cid" ] && return 0
    out=$(qmi_run --wds-noop --client-no-release-cid) || return 1
    cid=$(awk -F"'" '/CID:/ {print $2}' <<<"$out")
    [ -n "$cid" ] || return 1
    echo "$cid" > "$STATE_DIR/cid"
}

# `--client-no-release-cid` tells qmicli to allocate a client and deliberately leave it
# behind. That is right only when we are keeping an id we can act on later — the session
# has to stay addressable by a teardown. With no id recorded the same flag pins a client
# that nothing on the host can name, so no teardown can ever free it and the modem holds
# it until the module loses power: the leak this whole file is built to avoid, asked for
# in so many words. Without the flag qmicli releases its client at exit, which is exactly
# what an unremembered client should do.
client_args() {
    ensure_client >/dev/null 2>&1 || true
    client_args_recorded
}

# The same, without acquiring anything. Reading what a channel is doing must not cost a
# client — least of all because the question gets asked most when the channel is already
# in trouble and the pool is what is running out.
client_args_recorded() {
    local cid
    cid=$(cat "$STATE_DIR/cid" 2>/dev/null || true)
    [ -n "$cid" ] || return 0
    printf -- '--client-cid=%s --client-no-release-cid' "$cid"
}

# Drop the descriptor-bound state and the proxy holding it. Called only after repeated
# timeouts (see qmi_last_status), never after a refusal.
renew_device_access() {
    log "renewing access to $DEVICE after repeated timeouts"
    pkill -f "$QMI_PROXY_PATTERN" 2>/dev/null || true
    # Both belonged to the connection just dropped; a re-enumerated modem does not know them.
    rm -f "$STATE_DIR/cid" "$STATE_DIR/pdh"
}

setup_src_routing() {
    # Replies to inbound connections via MAIN_IFACE (SSH, port-forwarded 443) must
    # leave via MAIN_IFACE even during failover — asymmetric routing would kill them.
    local src gw
    src=$(ip -4 -br addr show "$MAIN_IFACE" | awk '{print $3}' | cut -d/ -f1)
    gw=$(ip route show default dev "$MAIN_IFACE" | awk '/via/ {print $3; exit}')
    [ -n "$src" ] && [ -n "$gw" ] || { log "src-routing: no address/gateway on $MAIN_IFACE — skipping"; return 0; }
    ip route replace default via "$gw" dev "$MAIN_IFACE" table "$SRC_TABLE"
    ip rule del from "$src" lookup "$SRC_TABLE" 2>/dev/null || true
    ip rule add from "$src" lookup "$SRC_TABLE" priority 100
}

teardown_src_routing() {
    local src
    src=$(ip -4 -br addr show "$MAIN_IFACE" | awk '{print $3}' | cut -d/ -f1)
    [ -n "$src" ] && ip rule del from "$src" lookup "$SRC_TABLE" 2>/dev/null || true
    ip route flush table "$SRC_TABLE" 2>/dev/null || true
}

session_connected() {
    # Asked through the client that owns the session. A fresh client is not bound to it and
    # reports no session, which sent every run down the cold-start path — tearing the
    # interface down and requesting a new session — instead of the idempotent one this
    # check exists to provide.
    qmi_run $(client_args) --wds-get-packet-service-status 2>/dev/null \
        | grep -q "Connection status: 'connected'"
}

apply_addressing() {
    # Extract IP/GW/DNS/MTU from the current QMI session and apply to wwan0.
    local settings ip mask prefix gw dns1 dns2 mtu
    # NB: unlike start-network, here qmicli prints values WITHOUT quotes
    settings=$(qmi --wds-get-current-settings) || { log "wds-get-current-settings failed"; return 1; }
    ip=$(awk '/IPv4 address:/ {print $NF}' <<<"$settings")
    mask=$(awk '/IPv4 subnet mask:/ {print $NF}' <<<"$settings")
    gw=$(awk '/IPv4 gateway address:/ {print $NF}' <<<"$settings")
    dns1=$(awk '/IPv4 primary DNS:/ {print $NF}' <<<"$settings")
    dns2=$(awk '/IPv4 secondary DNS:/ {print $NF}' <<<"$settings")
    mtu=$(awk '/MTU:/ {print $NF}' <<<"$settings")
    [ -n "$ip" ] && [ -n "$gw" ] || { log "no IPv4 settings in session"; return 1; }
    prefix=$(mask2prefix "${mask:-255.255.255.252}")

    ip addr flush dev "$IFACE"
    ip addr add "$ip/$prefix" dev "$IFACE"
    [ -n "$mtu" ] && ip link set "$IFACE" mtu "$mtu"
    ip route replace default via "$gw" dev "$IFACE" metric "$BACKUP_METRIC" onlink

    echo "$gw" > "$STATE_DIR/gw"
    # Operator DNS is assigned to the link, but default-route is off: in normal mode
    # resolution goes via the primary channel; these servers are activated only on failover.
    resolvectl dns "$IFACE" ${dns1:+$dns1} ${dns2:+$dns2} 2>/dev/null || true
    resolvectl default-route "$IFACE" false 2>/dev/null || true
    log "session up: $ip/$prefix gw=$gw mtu=${mtu:-?} dns=${dns1:-?},${dns2:-?}"
}

cmd_up() {
    mkdir -p "$STATE_DIR"
    [ -c "$DEVICE" ] || { log "$DEVICE not found — modem not in QMI mode?"; return 1; }
    # A re-enumeration recreates the netdev as well as the control device, and it may be
    # absent for a while or come back under another name. Addressing applied to an absent
    # interface fails quietly, leaving a session we believe is up and no traffic path —
    # indistinguishable in the logs from a working backup channel.
    if [ ! -d "$SYS_NET/$IFACE" ]; then
        local hint; hint=$(iface_missing_hint)
        log "$hint"
        # Once per absence: the unit retries every 30s and an alert per retry would bury the
        # one that matters. The marker lives in /run, so a reboot re-arms it.
        if [ ! -e "$STATE_DIR/iface_missing_alerted" ]; then
            : > "$STATE_DIR/iface_missing_alerted"
            alert "backup uplink cannot start: $hint"
        fi
        return 1
    fi
    rm -f "$STATE_DIR/iface_missing_alerted"
    setup_src_routing

    # idempotency: session already connected (unit restart) — just re-apply addressing
    if session_connected; then
        log "session already connected — re-applying addressing"
        apply_addressing
        return
    fi

    # raw-ip is required for qmi_wwan on modern kernels; can only be changed while the link is down
    ip link set "$IFACE" down
    echo Y > "$SYS_NET/$IFACE/qmi/raw_ip" 2>/dev/null || true
    ip link set "$IFACE" up

    local out pdh cid profile start_arg
    # Empty override means the modem's default profile, asked for by number. That is the
    # form that works from a cold start: on 2026-07-29 an explicit
    # `apn=internet.tele2.ru,ip-type=4` was refused with `no-service` for six hours
    # straight, while the default profile — holding that identical APN and that identical
    # IPv4 PDP type — succeeded on the first attempt. The values were never in dispute; the
    # form of the request was.
    if [ -n "$APN_OVERRIDE" ]; then
        start_arg="apn=$APN_OVERRIDE,ip-type=4"
    else
        profile=$(default_profile) \
            || { log "could not read the default profile number ($(qmi_last_status))"; return 1; }
        start_arg="3gpp-profile=$profile"
    fi
    out=$(qmi_run $(client_args) --wds-start-network="$start_arg") \
        || { log "wds-start-network failed ($(qmi_last_status)): $out"; return 1; }
    pdh=$(awk -F"'" '/Packet data handle:/ {print $2}' <<<"$out")
    cid=$(awk -F"'" '/CID:/ {print $2}' <<<"$out")
    echo "${pdh:-}" > "$STATE_DIR/pdh"
    # Only when we do not already hold one: this file is what makes the client reused
    # rather than re-acquired.
    [ -s "$STATE_DIR/cid" ] || echo "${cid:-}" > "$STATE_DIR/cid"

    apply_addressing || return 1
}

cmd_down() {
    local pdh cid
    pdh=$(cat "$STATE_DIR/pdh" 2>/dev/null || true)
    cid=$(cat "$STATE_DIR/cid" 2>/dev/null || true)
    if [ -n "$pdh" ] && [ -n "$cid" ]; then
        qmi --wds-stop-network="$pdh" --client-cid="$cid" 2>/dev/null || true
    fi
    restore_main_route
    teardown_src_routing
    ip route del default dev "$IFACE" metric "$BACKUP_METRIC" 2>/dev/null || true
    ip addr flush dev "$IFACE" 2>/dev/null || true
    ip link set "$IFACE" down 2>/dev/null || true
    rm -rf "$STATE_DIR"
    log "session down"
}

main_uplink_ok() {
    local t
    for t in $PING_TARGETS; do
        ping -c1 -W2 -I "$MAIN_IFACE" "$t" >/dev/null 2>&1 && return 0
    done
    return 1
}

enter_failover() {
    local gw fails
    # The precondition is asked of the live interface, never of a file. $STATE_DIR/gw is
    # written once, by apply_addressing, and nothing clears it short of `down` removing the
    # whole state directory — so once a session has come up and later died, the file stays
    # on disk and reads as fresh. Prod, 2026-09-18 07:37: session gone, session_fails at
    # the bound of 10, and `status` still printing gw: 100.84.1.56.
    #
    # Switching on that file puts the default route on an interface with no address, which
    # `onlink` permits by design and `ip route replace` reports as success — and then tells
    # the operator the switch worked. No traffic path at all, announced as a completed
    # failover: worse than not switching, because a false "handled" takes hands away from
    # the one place they are needed.
    #
    # Cleaning gw when the session drops would be the same defect from the other side — a
    # second record to keep in step with reality, going stale the moment something forgets
    # to update it. The address on the interface IS the state. Reading it is a local,
    # free read: deliberately not session_connected, which is a QMI transaction and on a
    # wedged stack costs 13 seconds of no answer — see the bound gate in session_step.
    if ! ip -4 -br addr show "$IFACE" 2>/dev/null | grep -q "[0-9]"; then
        log "failover refused: $IFACE carries no address — the backup cannot carry traffic either"
        # Both channels are down. The false alert removed above at least made someone look;
        # silence in its place would make the one state where nothing works the quietest
        # this channel has. Raised once per outage rather than every pass: `fails` is reset
        # the moment the primary answers, so the threshold pass re-arms itself and no
        # second bookkeeping file is needed to remember that we have already spoken.
        fails=$(read_counter fails)
        [ "$fails" -eq "$FAIL_THRESHOLD" ] \
            && alert "primary internet is down and the backup has no usable channel — no failover possible"
        return 1
    fi
    gw=$(cat "$STATE_DIR/gw" 2>/dev/null || true)
    [ -n "$gw" ] || { log "failover: $IFACE is addressed but no gw recorded — refusing"; return 1; }
    ip route replace default via "$gw" dev "$IFACE" metric "$FAILOVER_METRIC" onlink
    resolvectl default-route "$MAIN_IFACE" false 2>/dev/null || true
    resolvectl default-route "$IFACE" true 2>/dev/null || true
    touch "$STATE_DIR/failover"
    log "FAILOVER: primary channel is down, traffic via $IFACE (T2)"
    alert "primary internet is down — switched to backup via T2"
}

restore_main_route() {
    ip route del default dev "$IFACE" metric "$FAILOVER_METRIC" 2>/dev/null || true
    resolvectl default-route "$MAIN_IFACE" true 2>/dev/null || true
    resolvectl default-route "$IFACE" false 2>/dev/null || true
    rm -f "$STATE_DIR/failover"
}

read_counter() { cat "$STATE_DIR/$1" 2>/dev/null || echo 0; }

# Keep the data session up, bounded. Returns non-zero when the session is not up, but
# never exits: the caller has a second duty that must run regardless.
session_step() {
    local fails timeouts renewals

    fails=$(read_counter session_fails)
    timeouts=$(read_counter timeouts)
    renewals=$(read_counter renewals)

    # Past the bound the uplink stops trying on its normal schedule. Unbounded retrying is
    # what exhausted the modem's client pool: a mechanism that can neither succeed nor stop
    # makes the problem it was built to solve strictly worse. It still probes occasionally,
    # because a channel that has stopped trying entirely can never notice it could recover.
    #
    # The gate stands ABOVE the liveness check deliberately. That check is a QMI
    # transaction, and on a wedged stack it is 13 seconds of no answer — so asking it on
    # every pass while the bound said stop is the very unbounded retrying this gate exists
    # to prevent, wearing the name of a read. Prod, 2026-09-14, long after the alert had
    # fired: session_fails 85 against a bound of 10, and timeouts 1439 to show the cost.
    # What the bound paces is the probe's frequency, not its existence: a skipped pass asks
    # the modem nothing at all, and the slow-retry pass runs whole — recovery branch and
    # its alert included.
    #
    # It does not delay renewal. `renewals` is capped at MAX_RENEWALS and cleared only by a
    # success, and the passes before the bound are ungated, so both renewals are already
    # spent by the time the bound is reached — which is what `renewals: 2` in that same
    # measurement says. Gating stops burning transactions against a budget that is already
    # gone, so STALE_AFTER_TIMEOUTS stays as it is.
    if [ "$fails" -ge "$MAX_SESSION_FAILS" ]; then
        local since
        since=$(read_counter since_giveup)
        since=$((since + 1))
        echo "$since" > "$STATE_DIR/since_giveup"
        if [ "$since" -lt "$SLOW_RETRY_EVERY" ]; then
            return 1
        fi
        echo 0 > "$STATE_DIR/since_giveup"
    fi

    if session_connected; then
        # A live session is not a working channel. A re-enumeration recreates the netdev
        # and its address goes with it, while the QMI session survives and keeps
        # reporting `connected` — so every check passes and nothing carries traffic.
        #
        # This used to be repaired by accident: the liveness check was broken, always
        # reported "no session", and so every pass ran the cold path, which re-applies
        # addressing on its way through. Fixing that check removed the accident, which is
        # how this surfaced. Two defects had been holding each other up.
        if ! ip -4 -br addr show "$IFACE" 2>/dev/null | grep -q "[0-9]"; then
            log "session is up but $IFACE has no address — re-applying"
            apply_addressing || true
        fi
        if [ "$fails" -ne 0 ]; then
            log "session recovered after $fails failed attempt(s)"
            alert "backup uplink recovered after $fails failed attempt(s)"
        fi
        # A success clears the allowance, so a later unrelated outage gets a full one.
        # since_giveup needs no clearing here, and that is a consequence of the gate order
        # above rather than luck: the gate now runs on every pass, so this branch is only
        # ever reached with it already zeroed. When the liveness check came first, a
        # recovery noticed here skipped the gate entirely and left the count standing —
        # the next outage to reach the bound then got its first slow retry early.
        echo 0 > "$STATE_DIR/session_fails"
        echo 0 > "$STATE_DIR/timeouts"
        echo 0 > "$STATE_DIR/renewals"
        return 0
    fi
    [ "$(qmi_last_status)" = timeout ] && timeouts=$((timeouts + 1))

    # Renew only on repeated timeouts, never on refusals — see qmi_last_status.
    if [ "$timeouts" -ge "$STALE_AFTER_TIMEOUTS" ] && [ "$renewals" -lt "$MAX_RENEWALS" ]; then
        renew_device_access
        renewals=$((renewals + 1))
        timeouts=0
        echo "$renewals" > "$STATE_DIR/renewals"
    fi
    echo "$timeouts" > "$STATE_DIR/timeouts"

    log "QMI session dropped — re-establishing"
    if cmd_up; then
        echo 0 > "$STATE_DIR/session_fails"
        echo 0 > "$STATE_DIR/since_giveup"
        # if we were in failover — restore the priority route
        [ -f "$STATE_DIR/failover" ] && enter_failover
        return 0
    fi

    [ "$(qmi_last_status)" = timeout ] && { timeouts=$((timeouts + 1)); echo "$timeouts" > "$STATE_DIR/timeouts"; }
    fails=$((fails + 1))
    echo "$fails" > "$STATE_DIR/session_fails"
    if [ "$fails" -eq "$MAX_SESSION_FAILS" ]; then
        log "giving up after $fails consecutive failures — retrying slowed"
        alert "backup uplink down: $fails consecutive failures, retrying slowed"
    fi
    return 1
}

# What systemd runs. `cmd_up` on its own is the mechanism, not the policy: it asks the
# modem for a session and reports whether it got one, and nothing in it counts. Every
# guard this script has — the allowance, the timeout tally, the renewal budget — lives in
# `session_step`, and `session_step` was reachable only from the watchdog. So the one path
# a supervisor drives on a timer of its own was the one path with no bound on it, which is
# how a restart counter reached 1122: each restart was a fresh attempt as far as the script
# was concerned, and the allowance it was supposed to spend never moved.
#
# The lock matters for the same reason. The timer fires every 30s and the unit's own
# `Restart=` fires every 30s, so two runs can be inside session management at once against
# one modem — and `ensure_client` is read-then-write on a single file, so both can find no
# client, both allocate one, and only the loser's id is recorded. The other is held by the
# modem with nothing on the host naming it.
#
# Losing the lock is not a failure: the run holding it is the watchdog, which owns the
# session, carries the same allowance and raises the same alert. Saying so and standing
# down is the honest answer, and `status` still reports what the channel is actually doing.
cmd_up_supervised() {
    mkdir -p "$STATE_DIR"
    exec 9>"$STATE_DIR/lock"
    if ! flock -n 9; then
        # Standing down is only honest while there is a channel for the holder to manage. With
        # the interface absent the holder has nothing to hold, and a green unit would say the
        # backup is up when it is not — it did, for hours, on 2026-10-04.
        if [ ! -d "$SYS_NET/$IFACE" ]; then
            log "another run holds the lock, but $(iface_missing_hint)"
            return 1
        fi
        log "another wwan-backup run holds the lock — leaving the session to it"
        return 0
    fi
    session_step
    step_rc=$?
    # An alert that neither left nor was held is a fault this run must not exit green
    # with: the once-per-transition alerts above are the only witness, and the next tick
    # finds the counters already reset. The unit's Restart=on-failure re-runs `up` once,
    # which finds the session already standing and goes quiet — one restart, not a loop.
    [ "$ALERT_RC" -eq 2 ] && return 2
    return "$step_rc"
}

cmd_watchdog() {
    mkdir -p "$STATE_DIR"
    exec 9>"$STATE_DIR/lock"
    flock -n 9 || exit 0   # previous run still in progress

    # 1) keep QMI session alive.
    #
    # Never with `exit`: this run has a second, independent duty below, and `cmd_up`'s own
    # `exit 1` used to take the whole script down with it — so while QMI was broken the
    # primary uplink was never tested, its counters never advanced, and failover could not
    # happen. The 2026-07-29 incident hid that because only one thing was broken at a time.
    session_step || true

    # 2) primary channel health (strictly via MAIN_IFACE, routing table does not affect this)
    local fails oks
    fails=$(cat "$STATE_DIR/fails" 2>/dev/null || echo 0)
    oks=$(cat "$STATE_DIR/oks" 2>/dev/null || echo 0)
    if main_uplink_ok; then
        oks=$((oks+1)); fails=0
    else
        fails=$((fails+1)); oks=0
    fi
    echo "$fails" > "$STATE_DIR/fails"
    echo "$oks" > "$STATE_DIR/oks"

    # 3) hysteresis
    if [ ! -f "$STATE_DIR/failover" ] && [ "$fails" -ge "$FAIL_THRESHOLD" ]; then
        enter_failover
    elif [ -f "$STATE_DIR/failover" ] && [ "$oks" -ge "$OK_THRESHOLD" ]; then
        restore_main_route
        log "RESTORE: primary channel is back, traffic returned via $MAIN_IFACE"
        alert "primary internet restored — switched back from backup"
    fi

    # 4) take out anything that could not be delivered earlier. This runs here rather than on a
    # timer of its own because this tick is the most reliable heartbeat on the host, and because
    # a held alert would otherwise wait for the next alert to be raised — which, if the held one
    # said the uplink had failed, could be a very long time.
    [ -x "$ALERT_SENDER" ] && "$ALERT_SENDER" --drain >/dev/null 2>&1
    return "$ALERT_RC"
}

cmd_status() {
    echo "=== QMI ==="
    qmi $(client_args_recorded) --wds-get-packet-service-status 2>&1 || true
    echo "=== state ==="
    for f in pdh cid gw fails oks failover session_fails timeouts renewals; do
        [ -e "$STATE_DIR/$f" ] && echo "$f: $(cat "$STATE_DIR/$f" 2>/dev/null)"
    done
    [ -f "$STATE_DIR/failover" ] && echo ">>> FAILOVER MODE <<<"
    # A channel that has given up looks identical to a healthy one from the outside; say so.
    if [ "$(read_counter session_fails)" -ge "$MAX_SESSION_FAILS" ]; then
        echo ">>> GAVE UP after $(read_counter session_fails) consecutive failures — retrying slowed to 1 in $SLOW_RETRY_EVERY passes <<<"
    fi
    if [ ! -d "$SYS_NET/$IFACE" ]; then
        echo ">>> $(iface_missing_hint) <<<"
    fi
    echo "=== routes ==="
    ip route show default
    echo "=== resolved ==="
    resolvectl status "$IFACE" 2>/dev/null | head -8 || true
}

cmd_test_alert() {
    # Exercises the real alert() rather than a copy of it, because the question this answers
    # — which route actually delivered — was previously only askable by staging a failover,
    # and a genuine outage is a poor price for checking a curl. To prove the relay carried
    # it, blackhole the direct route for the duration: the message still arriving is the
    # whole claim.
    alert "test alert — ignore (checking which route delivers)"
    echo "sent; if no message arrives, 'journalctl -t wwan-backup' names the failure"
    # Non-zero says the answer is already "no" — nothing was sent and nothing is held.
    return "$ALERT_RC"
}

case "${1:-}" in
    up)         cmd_up_supervised ;;
    down)       cmd_down ;;
    watchdog)   cmd_watchdog ;;
    status)     cmd_status ;;
    test-alert) cmd_test_alert ;;
    *) echo "usage: $0 up|down|watchdog|status|test-alert" >&2; exit 2 ;;
esac
