#!/usr/bin/env python3
"""One AT+CFUN=1,1 on the given port, then exit. Use when USB ports got renumbered.

    python3 modem-reset.py /dev/ttyUSB3

sms-gate MUST be stopped. Afterwards wait ~40 s and check `ls /dev/ttyUSB*`:
the AT ports should be ttyUSB2 and ttyUSB3 again.
"""
import sys
import time

import serial

s = serial.Serial(sys.argv[1], 115200, timeout=1)
s.write(b"AT\r")
time.sleep(0.5)
print("AT ->", s.read(200).decode("latin-1").split())
s.write(b"AT+CFUN=1,1\r")
time.sleep(1.0)
print("CFUN=1,1 ->", s.read(200).decode("latin-1").split())
s.close()
