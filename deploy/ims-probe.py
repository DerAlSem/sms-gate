#!/usr/bin/env python3
"""Read the IMS settings of the modem and, if given a number, try one outgoing call.

    python3 ims-probe.py [number]

Reads: QCFG ims, QIMSCFG (IMS_ENABLE, IMPI, IMPU, DOMAIN), registration, MBN.
With a number it enables call-state reports (QINDCFG ccinfo), dials with ATD,
prints what the modem says for up to 25 s, and hangs up. A call that connects
is a real call and is billed; hang-up happens at once.

Needs the command port, so sms-gate MUST be stopped first. IMPI/IMPU/DOMAIN
derive from the SIM's IMSI: do not paste them anywhere public.
"""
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

NUMBER = sys.argv[1] if len(sys.argv) > 1 else None
READ = ["AT+CFUN?", "AT+CPIN?", "AT+COPS?", 'AT+QCFG="ims"', 'AT+QIMSCFG="IMS_ENABLE"',
        "AT+CEREG?", "AT+QNWINFO",
        'AT+QMBNCFG="select"', "AT+CLCC"]
T0 = time.monotonic()
PORT = find_port()
if PORT is None:
    sys.exit("no /dev/ttyUSB* answers AT: is sms-gate stopped?")
print("port:", PORT, flush=True)
s = serial.Serial(PORT, 115200, timeout=1)


def say(msg):
    print(f"[{time.monotonic() - T0:4.0f}s] {msg}", flush=True)


def at(cmd, wait=0.8):
    s.reset_input_buffer()
    s.write((cmd + "\r").encode())
    time.sleep(wait)
    return " ".join(s.read(3000).decode("latin-1").split())


for c in READ:
    say(f"{c} -> {at(c)}")

if NUMBER:
    say('QINDCFG ccinfo,1 -> ' + at('AT+QINDCFG="ccinfo",1'))
    s.reset_input_buffer()
    s.write(f"ATD{NUMBER};\r".encode())
    end = time.monotonic() + 25
    while time.monotonic() < end:
        chunk = " ".join(s.read(500).decode("latin-1").split())
        if chunk:
            say(f"modem: {chunk}")
        if "NO CARRIER" in chunk or "ERROR" in chunk or "BUSY" in chunk:
            break
    say("ATH -> " + at("ATH"))
    say("CEER -> " + at("AT+CEER"))
    say("CLCC after -> " + at("AT+CLCC"))
