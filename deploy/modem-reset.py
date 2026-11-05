#!/usr/bin/env python3
"""One AT+CFUN=1,1 on the given port, then exit. Use when USB ports got renumbered.

    python3 modem-reset.py [/dev/ttyUSB3]

Without a port, the first /dev/ttyUSB* that answers AT is used.

sms-gate MUST be stopped. Afterwards wait ~40 s and check `ls /dev/ttyUSB*`:
the AT ports should be ttyUSB2 and ttyUSB3 again.
"""
import glob
import sys
import time

import serial


def find_port():
    for p in sorted(glob.glob("/dev/ttyUSB*")):
        try:
            c = serial.Serial(p, 115200, timeout=1)
            c.write(b"AT\r")
            time.sleep(0.4)
            ok = b"OK" in c.read(200)
            c.close()
            if ok:
                return p
        except (serial.SerialException, OSError):
            pass
    return None


port = sys.argv[1] if len(sys.argv) > 1 else find_port()
if port is None:
    sys.exit("no /dev/ttyUSB* answers AT")
print("port:", port)
s = serial.Serial(port, 115200, timeout=1)
s.write(b"AT\r")
time.sleep(0.5)
print("AT ->", s.read(200).decode("latin-1").split())
s.write(b"AT+CFUN=1,1\r")
time.sleep(1.0)
print("CFUN=1,1 ->", s.read(200).decode("latin-1").split())
s.close()
