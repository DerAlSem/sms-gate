"""SG-31: one PAID flash call (≈0.8 ₽), straight to uCaller,
bypassing the gateway's ladder — isolates vendor → operator →
handset from everything this gateway does.

Same body the adapter sends (phone as JSON number, code as
string, unique). Then polls the free getInfo until the vendor
settles. Watch the handset: the caller number's last 4 digits
should be the printed code. The key is never printed.

Run on the host, as the service user:
    sudo -u smsgate python3 sg31_call.py 7XXXXXXXXXX
"""
import json
import random
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
import uuid

DB = "/opt/sms-gate/data/sms.db"
API = "https://api.ucaller.ru/v1.0/"
if len(sys.argv) != 2 or not sys.argv[1].isdigit():
    sys.exit("usage: sg31_call.py 7XXXXXXXXXX (digits only)")
PHONE = int(sys.argv[1])

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
rows = dict(con.execute(
    "SELECT key, value FROM settings"
    " WHERE key IN ('ucaller_key', 'ucaller_service_id')"))
key, sid = rows.get("ucaller_key"), rows.get("ucaller_service_id")
if not key or not sid:
    sys.exit(f"no ucaller credential in {DB}")
AUTH = {"Authorization": f"Bearer {key}.{sid}",
        "User-Agent": "sms-gate/1.0"}


def call(method, body=None, params=None):
    url = API + method
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={
        **AUTH, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


code = f"{random.randint(0, 9999):04d}"
t0 = time.time()
env = call("initCall", {"phone": PHONE, "code": code,
                        "unique": str(uuid.uuid4())})
print(time.strftime("%H:%M:%S"), "initCall", json.dumps(
    env, ensure_ascii=False))
if not env.get("status"):
    sys.exit("REFUSED — nothing was placed")
uid = env["ucaller_id"]
print(f">>> expect a call ending in {code} — watch the handset")

info = {}
for _ in range(20):
    time.sleep(5)
    info = call("getInfo", params={"uid": uid})
    if info.get("call_status") != -1:
        break
print(f"+{time.time() - t0:.0f}s getInfo", json.dumps(
    info, ensure_ascii=False))
print("getBalance", json.dumps(call("getBalance"), ensure_ascii=False))
