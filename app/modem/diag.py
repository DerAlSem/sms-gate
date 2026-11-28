"""Pure decoders for modem AT diagnostic responses (no I/O). Each takes the raw
AT response string and returns a dict; an unparseable input returns {}."""

import re

_REG_STATUS = {
    0: "not registered", 1: "registered (home)", 2: "searching",
    3: "registration denied", 4: "unknown", 5: "registered (roaming)",
}
_ACT = {
    0: "GSM", 1: "GSM Compact", 2: "UTRAN", 3: "GSM/EGPRS",
    4: "UTRAN/HSDPA", 5: "UTRAN/HSUPA", 6: "UTRAN/HSDPA+HSUPA",
    7: "LTE (E-UTRAN)",
}


def decode_cpin(resp: str) -> dict:
    m = re.search(r'\+CPIN:\s*(\S+)', resp)
    return {"state": m.group(1)} if m else {}


def decode_reg(resp: str) -> dict:
    m = re.search(r'\+C[EG]?REG:\s*\d+,\s*(\d+)', resp)
    if not m:
        return {}
    stat = int(m.group(1))
    return {"stat": stat, "status": _REG_STATUS.get(stat, "unknown")}


def decode_csq(resp: str) -> dict:
    m = re.search(r'\+CSQ:\s*(\d+),\s*(\d+)', resp)
    if not m:
        return {}
    rssi, ber = int(m.group(1)), int(m.group(2))
    dbm = None if rssi == 99 else -113 + 2 * rssi
    return {"rssi": rssi, "dbm": dbm, "ber": ber}


def decode_cops(resp: str) -> dict:
    m = re.search(r'\+COPS:\s*\d+,\s*\d+,\s*"([^"]*)",\s*(\d+)', resp)
    if not m:
        return {}
    act = int(m.group(2))
    return {"operator": m.group(1), "act": act, "rat": _ACT.get(act, str(act))}


_SERVICE_DOMAIN = {0: "CS only", 1: "PS only", 2: "CS & PS"}


def decode_servicedomain(resp: str) -> dict:
    """`AT+QCFG="servicedomain"` — which domains the module registers for at all.

    Vendor manual (EC25/EC21 AT commands, shared by the EP06 series): 0 CS only,
    1 PS only, 2 CS & PS.

    An unreadable response returns `{}`. `0` is itself a meaningful value here, so a
    failed read must not render as one: that would report the opposite of the case
    under suspicion.
    """
    m = re.search(r'\+QCFG:\s*"servicedomain"\s*,\s*(\d+)', resp)
    if not m:
        return {}
    domain = int(m.group(1))
    return {"domain": domain, "service": _SERVICE_DOMAIN.get(domain, "unknown")}


def decode_csca(resp: str) -> dict:
    m = re.search(r'\+CSCA:\s*"([^"]*)"', resp)
    return {"smsc": m.group(1)} if m else {}


def decode_qnwinfo(resp: str) -> dict:
    m = re.search(r'\+QNWINFO:\s*"([^"]*)",\s*"([^"]*)",\s*"([^"]*)",\s*(\d+)', resp)
    if not m:
        return {}
    return {"act": m.group(1), "operator": m.group(2),
            "band": m.group(3), "channel": int(m.group(4))}


def decode_qcsq(resp: str) -> dict:
    m = re.search(r'\+QCSQ:\s*"([^"]*)"\s*,\s*(.+)', resp)
    if not m:
        return {}
    sysmode = m.group(1)
    nums = []
    for tok in m.group(2).split(","):
        tok = tok.strip()
        try:
            nums.append(int(tok))
        except ValueError:
            pass
    out = {"sysmode": sysmode, "values": nums}
    if sysmode.upper().endswith("LTE") and len(nums) >= 4:   # Quectel LTE order
        out.update(rssi=nums[0], rsrp=nums[1], sinr=nums[2], rsrq=nums[3])
    return out


def _render_signal(parsed: dict) -> str | None:
    dbm = parsed.get("dbm")
    return f"{dbm}dBm" if dbm is not None else None


def _render_operator(parsed: dict) -> str | None:
    name = parsed.get("operator")
    return f"{name}/{parsed.get('rat', '?')}" if name else None


# The readings an alert carries. Four, not fourteen: `_bounded(record.getMessage(), 500)`
# truncates what Telegram delivers, and a summary that needs truncating loses the reading
# it was added for. These four are the ones that answer the question the operator actually
# has — is this the radio, the network, or the card.
#
# 🔴 One declaration, serving both the asking and the printing. Two lists drift, and the
# drift is silent in the worst direction: `summarise_for_alert` renders a reading it did
# not get as `?`, which is indistinguishable from a modem that did not answer — so a
# gateway that quietly stopped asking looks exactly like a modem that stopped answering.
# The sweep is filtered by the keys below and the line is printed from the same rows, so
# the two cannot come apart without this tuple being edited.
_ALERT_READINGS = (
    ("SIM",      "sim",      lambda p: p.get("state")),
    ("reg",      "cs_reg",   lambda p: p.get("status")),
    ("signal",   "signal",   _render_signal),
    ("operator", "operator", _render_operator),
)

# What the alert path asks the modem for. Derived, never maintained by hand.
ALERT_KEYS = tuple(key for _, key, _ in _ALERT_READINGS)


def summarise_for_alert(diag: list[dict]) -> str:
    """One line of observations for an operator alert, from a collect_diagnostics() result.

    Reports; does not conclude. On 2026-09-06 every alert of a two-hour outage read
    "check antenna/operator" while the signal had never been read and the fault was the
    SIM — a guess presented as a finding, and it was acted on. A reading the gateway does
    not have is rendered `?` rather than left out, because a silently absent field reads
    as a field that was fine.
    """
    by_key = {item.get("key"): item for item in diag}

    alive = by_key.get("alive")
    if alive is not None and alive.get("error"):
        return f"observations unavailable: {alive['error']}".rstrip(": ")

    parts = []
    for label, key, render in _ALERT_READINGS:
        item = by_key.get(key) or {}
        parts.append(f"{label}={render(item.get('parsed') or {}) or '?'}")
    return " ".join(parts)
