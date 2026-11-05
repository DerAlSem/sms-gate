#!/usr/bin/env python3
"""Undo ims-cfun-cycle.py's extra switch: AT+QIMSCFG="ims_enable",0, then reboot.

Prints the registration state every 10 s so a silent wait is visible.
Needs the command port: sms-gate MUST be stopped.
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

T0 = time.monotonic()
s = None


def say(m):
    print(f"[{time.monotonic() - T0:4.0f}s] {m}", flush=True)


def at(cmd, wait=0.8):
    global s
    for _ in range(2):
        try:
            s.reset_input_buffer()
            s.write((cmd + "\r").encode())
            time.sleep(wait)
            return " ".join(s.read(2000).decode("latin-1").split())
        except (serial.SerialException, OSError, termios.error):
            reopen()
    return "(no port)"


def reopen():
    global s
    s = None
    while time.monotonic() - T0 < 900:
        try:
            PORT = find_port()
            if PORT is None:
                time.sleep(1)
                continue
            c = serial.Serial(PORT, 115200, timeout=1)
            c.write(b"AT\r")
            time.sleep(0.4)
            if b"OK" in c.read(200):
                # See ims-cfun-cycle.py: confirm the port survives the second
                # enumeration before keeping it, and never leave a dead one open.
                time.sleep(8)
                c.write(b"AT\r")
                time.sleep(0.4)
                if b"OK" in c.read(200):
                    s = c
                    return
            c.close()
        except (serial.SerialException, OSError, termios.error):
            pass
        time.sleep(1)
    sys.exit("port did not come back")


reopen()
say("ims_enable,0 -> " + at('AT+QIMSCFG="ims_enable",0'))
say("read back -> " + at('AT+QIMSCFG="ims_enable"'))
say("CFUN=1,1 -> " + at("AT+CFUN=1,1", 1.0))
time.sleep(5)
reopen()
say("port is back")
while time.monotonic() - T0 < 900:
    r = at("AT+CEREG?")
    say(r)
    if re.search(r"\+CEREG:\s*\d+,\s*[15]\b", r):
        say("registered; " + at('AT+QCFG="ims"'))
        break
    time.sleep(10)
