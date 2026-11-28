"""SG-31: what uCaller itself knows about a flash call that
reported call_status=1 but never reached the handset.

getInfo is free. Prints the vendor's full answer for each uid,
phone_info included (operator, region, mnp) — the gateway does
not store it. The key is read from `settings` and never printed.

Run on the host, as the service user:
    sudo -u smsgate python3 sg31_getinfo.py [uid ...]
Default uid: 57289089 (25.09.2026 18:35, 7985***0019).
"""
import json
import sqlite3
import sys
import urllib.parse
import urllib.request

DB = "/opt/sms-gate/data/sms.db"
URL = "https://api.ucaller.ru/v1.0/getInfo"
UIDS = sys.argv[1:] or ["57289089"]

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
rows = dict(con.execute(
    "SELECT key, value FROM settings"
    " WHERE key IN ('ucaller_key', 'ucaller_service_id')"))
key, sid = rows.get("ucaller_key"), rows.get("ucaller_service_id")
if not key or not sid:
    sys.exit(f"no ucaller credential in {DB}")
AUTH = {"Authorization": f"Bearer {key}.{sid}",
        "User-Agent": "sms-gate/1.0"}

for uid in UIDS:
    q = urllib.parse.urlencode({"uid": uid})
    req = urllib.request.Request(f"{URL}?{q}", headers=AUTH)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            print(uid, r.status, json.dumps(
                json.loads(r.read()), ensure_ascii=False))
    except Exception as e:  # noqa: BLE001 - a probe reports
        print(uid, "no answer", type(e).__name__, e)

# Free: rub_balance is what is left AFTER charges. 1000.0 before
# the first paid call (getInfo above) and 999.2 now means the
# 0.8 was really taken; 1000.0 now means it was not.
req = urllib.request.Request(
    "https://api.ucaller.ru/v1.0/getBalance", headers=AUTH)
with urllib.request.urlopen(req, timeout=15) as r:
    print("getBalance", r.status, r.read().decode())
