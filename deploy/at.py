#!/usr/bin/env python3
"""Send one or more AT commands to the modem and print the answers.

    python3 at.py 'AT+CFUN=1' 'AT+CFUN?' 'AT+CEREG?'

Finds the command port itself (first /dev/ttyUSB* that answers AT).
sms-gate MUST be stopped. Does not reboot anything unless you send CFUN=1,1.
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


port = find_port()
if port is None:
    sys.exit("no /dev/ttyUSB* answers AT: is sms-gate stopped?")
print("port:", port)
s = serial.Serial(port, 115200, timeout=1)
for cmd in sys.argv[1:]:
    s.reset_input_buffer()
    s.write((cmd + "\r").encode())
    time.sleep(1.5)
    print(cmd, "->", " ".join(s.read(2000).decode("latin-1").split()), flush=True)
s.close()
