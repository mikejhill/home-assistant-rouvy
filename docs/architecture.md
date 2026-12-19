# Architecture

```text
codapact-rouvy (PyPI)          Generated client for riders.rouvy.com: addresses, forms, decoding,
                               sign-in, session renewal, and errors

custom_components/rouvy/       Home Assistant integration (HACS installs only this folder)
├── api.py                     RouvyClientFactory: builds the coda's client and sign-in; signer slot
├── client.py                  RouvyClient: runs coda calls in the executor, translates errors,
│                              validates changes
├── parsers.py                 Rouvy's answers -> immutable models
├── fields.py                  Forgiving, typed access to fields that Rouvy may rename or drop
├── models.py                  Immutable models with as_json()
├── exceptions.py              Errors the config flow, coordinator, and actions handle
├── coordinator.py             Polls hourly: profile (required) + 10 optional sections concurrently
├── sensor.py                  Sensor descriptions computed from an immutable RouvySnapshot
├── services.py                Update and query actions
├── config_flow.py             User, reauth, and reconfigure steps
└── diagnostics.py             Redacted snapshot export
```

## Request flow

1. The coda is synchronous, so `RouvyClient` runs each call in Home Assistant's
   executor. At most four sections are fetched at the same time.
2. The coda's `AccountLogin` signs in before the first request and keeps the
   session's cookies in memory. When Rouvy ends the session, it signs in once
   more for all waiting requests and sends them again.
3. Answers arrive as decoded data with Rouvy's own field names. The coda's
   response checks are off here: Rouvy adds and renames fields without notice,
   and the parsers use whatever is present.
4. Coda errors become integration errors, so a wrong password, a disabled
   account, a firewall block, and an outage each get their own message.

## Data sources

| Data | Coda operation |
| --- | --- |
| Profile | `account.get_settings` |
| Profile, units, and privacy changes | `account.update_profile`, `account.update_body_metrics`, `account.update_privacy` |
| Zones and FTP | `account.get_zones`, `account.update_zones` |
| Connected apps | `account.list_connected_apps` |
| Friends | `account.get_account` |
| Activities, totals, career | `profile.get_overview` |
| Weekly stats | `activities.get_month_stats` |
| Challenges | `challenges.list_challenges`, `challenges.join_challenge` |
| Favorite routes | `routes.get_collection` |
| Events | `events.get_events_home`, `events.join_event`, `events.leave_event` |
| Achievements, trophies | `profile.get_achievements`, `profile.get_trophies` |

The website addresses behind them are in the
[API definition](https://github.com/mikejhill/codapact-rouvy).

## Rouvy's firewall

`RouvyClientFactory.signer` is the slot for what Rouvy asks of a known program.
It receives each request, sign-in included, right before it is sent, and returns
it with a header or signature. Fixed headers need one line:

```python
signer = HeaderSigner({"X-Name": "value"})  # from codapact_rouvy._account
```

A key belongs to the user, so it must not be committed: read it from the config
entry. The integration never imitates a browser or solves a challenge.

## Decisions

See [ADR 0002](adr/0002-login-and-session-handling.md) and
[ADR 0003](adr/0003-published-coda.md).
