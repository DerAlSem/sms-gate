#!/usr/bin/env python3
"""Re-enable IMS and reboot the modem: QCFG ims,1 + QIMSCFG ims_enable,1, then CFUN=1,1.

QIMSCFG "ims_enable" is a second switch (since R03A05) that read 0,0 on 05.11.2026
while QCFG ims already read 1; undo with AT+QIMSCFG="ims_enable",0.

The IMS admission on the EP06-E can be lost while SMS keeps working
(seen 09.10 and 04.11.2026). docs/modem.md "Turning it on" is this
procedure. CFUN=1,1 re-enumerates USB, and more than once: a port that
answered AT can vanish again while the module boots, so every command
here survives that and reopens the port.

Needs the command port, so sms-gate MUST be stopped first. Reading is
printed before and after. Proof the route is back is a live call to the
SIM and an `Incoming call from` line in the journal, not this output.
"""
import re
import glob
import sys
import termios
import time

import serial


def find_port(explicit=None):
    """First /dev/ttyUSB* that answers AT. Ports renumber after a reset, so the
    command port is found, never hardcoded. An explicit path wins."""
    if explicit:
        return explicit
    for p in sorted(glob.glob("/dev/ttyUSB*")):
        try:
            c = serial.Serial(p, 115200, timeout=1)
            c.write(b"AT\r")
            time.sleep(0.4)
            ok = b"OK" in c.read(200)
            c.close()
            if ok:
                return p
        except (serial.SerialException, OSError, termios.error):
            pass
    return None

EXPLICIT = sys.argv[1] if len(sys.argv) > 1 else None
CEILING = 1500.0          # whole run
VOLTE_WAIT = 600.0        # after registering, how long to watch for volte_cap=1
READ = ['AT+QCFG="ims"', 'AT+QIMSCFG="ims_enable"', 'AT+CLCC', "AT+CEREG?", "AT+COPS?", "AT+QNWINFO", "AT+CSQ",
        'AT+QMBNCFG="list"', 'AT+QMBNCFG="autosel"']
CEREG = re.compile(r"\+CEREG:\s*\d+\s*,\s*(\d+)")
IMS = re.compile(r'"ims"\s*,\s*(\d+)\s*,\s*(\d+)')
T0 = time.monotonic()
s = None


def say(msg):
    print(f"[{time.monotonic() - T0:5.0f}s] {msg}", flush=True)


def raw(cmd, wait=0.6):
    s.reset_input_buffer()
    s.write((cmd + "\r").encode())
    time.sleep(wait)
    return " ".join(s.read(2000).decode("latin-1").split())


def at(cmd, wait=0.6):
    """One command; if the port died under it, reopen and ask once more."""
    global s
    for _ in range(2):
        try:
            return raw(cmd, wait)
        except (serial.SerialException, OSError, termios.error):
            reopen(T0 + CEILING)
    return "(no port)"


def reopen(deadline):
    global s
    try:
        if s is not None:
            s.close()
    except Exception:
        pass
    s = None
    while time.monotonic() < deadline:
        try:
            port = find_port(EXPLICIT)
            if port is None:
                time.sleep(1)
                continue
            cand = serial.Serial(port, 115200, timeout=1)
            cand.write(b"AT\r")
            time.sleep(0.4)
            if b"OK" in cand.read(200):
                # The module re-enumerates USB more than once while it boots. A port
                # that answered AT in the first, brief enumeration is dead a moment
                # later and, left open, keeps its tty index: the real ports then
                # come up renumbered. Hold the candidate only if it stays up.
                time.sleep(8)
                cand.write(b"AT\r")
                time.sleep(0.4)
                if b"OK" in cand.read(200):
                    s = cand
                    return
            cand.close()
        except (serial.SerialException, OSError, termios.error):
            pass
        time.sleep(1)
    sys.exit("the port did not come back")


def dump(tag):
    for c in READ:
        say(f"{tag} {c} -> {at(c)}")


reopen(time.monotonic() + 10)
dump("before")
say('QCFG ims,1 -> ' + at('AT+QCFG="ims",1'))
say('QIMSCFG ims_enable,1 -> ' + at('AT+QIMSCFG="ims_enable",1'))
say('read back -> ' + at('AT+QIMSCFG="ims_enable"'))
say("CFUN=1,1 -> " + at("AT+CFUN=1,1", 1.0))
time.sleep(5)
reopen(T0 + CEILING)
say("port is back")
while time.monotonic() - T0 < CEILING:
    m = CEREG.search(at("AT+CEREG?"))
    if m and m.group(1) in ("1", "5"):
        say(f"registered (stat {m.group(1)})")
        break
    time.sleep(3)
else:
    sys.exit("did not register within the ceiling")

t_reg = time.monotonic()
while time.monotonic() - t_reg < VOLTE_WAIT:
    m = IMS.search(at('AT+QCFG="ims"'))
    say("ims " + (f"{m.group(1)},{m.group(2)}" if m else "unreadable"))
    if m and m.group(2) == "1":
        say("VoLTE is up")
        break
    time.sleep(20)
else:
    say("VoLTE did not come up in the wait")
dump("after")
