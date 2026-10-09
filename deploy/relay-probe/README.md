# Relay probe

Answers the one question nothing else on this system answers: **is the far-end relay still
carrying traffic to Telegram?**

Every caller in this repository tries the relay first, but "first" is only exercised when
something is sent, and while the wire is up the direct route answers anyway. On the wired
link the router's DNS interception even substitutes Telegram's names with its own proxy
address, so everything looks healthy from the house. A relay that has been dead for months
has no symptom — the first witness would be the wired outage during which nothing could be
reported, which is the one occasion when the discovery is useless. This project has been
bitten by exactly that shape twice.

## What "carrying" means

The probe calls the relay's Bot API clause with a deliberately invalid token and requires
**the vendor's own 401**. Only Telegram produces that 401; a 502 is the relay's nginx
saying it cannot reach Telegram, and a timeout means the relay did not answer at all. A
probe satisfied by any answer would test the relay's nginx, not the route — which is the
failure this exists to detect, wearing the costume of a pass.

The Gateway API clause under `/gatewayapi/` is not probed here: its invalid-credential
answer is not established by capture the way the Bot API's 401 is, and a probe must not
infer. The rung that uses it (`route-sends-by-operator`, task 1.12) surfaces its own
failures when it sends; when a captured 401 shape exists for it, add the second call to
this probe.

## No name is resolved at the house

The router's DNS interception answers Telegram's names with its own proxy, so a
name-based probe would measure the router and pass while the relay is dead. The relay is
addressed by its tunnel address; `RELAY_ADDR` holding a name is refused, with exit 2.

No message is ever sent: the token is deliberately not a token, and an alerting path
proved by sending alerts is a path that alerts about itself.

## Alerts

Through the ordinary path (`sms-gate-alert`), once per outage: two bad checks in a row
raise the alert, then one reminder an hour while it stays broken, then one line when it
carries again. The alert about a dead relay leaves by the direct route — which works while
the wire is up, exactly the window in which a dead relay must be reported.

## Install

```sh
sudo install -m 755 relay-probe.sh /usr/local/sbin/relay-probe
sudo install -m 644 relay-probe.service relay-probe.timer /etc/systemd/system/
sudo tee /etc/relay-probe.env >/dev/null <<'ENVEOF'
# The relay, by address — never by name. The tunnel far end on port 80.
RELAY_ADDR=http://10.10.10.1
ENVEOF
sudo chmod 600 /etc/relay-probe.env
sudo systemctl daemon-reload
sudo systemctl enable --now relay-probe.timer
```

Verify by hand before trusting it:

```sh
sudo /usr/local/sbin/relay-probe ; echo "exit=$?"
```

Should exit `0` silently (the vendor's 401 to an invalid token). To see it fail, point
`RELAY_ADDR` at a port nothing answers on and run it twice — the alert fires on the
second, and the unit shows failed from the first.

## Tuning

| Variable | Default | Why |
|---|---|---|
| `FAIL_THRESHOLD` | 2 | An nginx reload is one bad check, not an outage. |
| `REMIND_EVERY` | 12 | One reminder an hour at the 5-minute cadence, not one every five minutes. |
| `TIMEOUT` | 20 | The probe is one `getMe` with an invalid token; the vendor answers in well under a second when the route is alive. |
