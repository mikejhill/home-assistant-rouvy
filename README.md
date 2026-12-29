# Home Assistant Rouvy Integration

[![CI](https://github.com/mikejhill/home-assistant-rouvy/actions/workflows/ci.yml/badge.svg)](https://github.com/mikejhill/home-assistant-rouvy/actions/workflows/ci.yml)
[![Rouvy contract](https://github.com/mikejhill/home-assistant-rouvy/actions/workflows/contract.yml/badge.svg)](https://github.com/mikejhill/home-assistant-rouvy/actions/workflows/contract.yml)
[![Docs](https://img.shields.io/badge/docs-site-orange)](https://mikejhill.github.io/home-assistant-rouvy/)
[![License](https://img.shields.io/github/license/mikejhill/home-assistant-rouvy)](https://github.com/mikejhill/home-assistant-rouvy/blob/main/LICENSE)

A [Home Assistant](https://www.home-assistant.io/) integration for the
[Rouvy](https://rouvy.com/) indoor cycling platform, installable with
[HACS](https://hacs.xyz/). It turns your Rouvy account into sensors (profile,
weekly, monthly and yearly totals, last ride, challenges, events, routes,
career, friends) and actions you can call from automations.

It reads the same data as the riders.rouvy.com website, hourly, through
[codapact-rouvy](https://github.com/mikejhill/codapact-rouvy): a generated
client, command line, and API definition for the website. See the [project charter](https://mikejhill.github.io/home-assistant-rouvy/project-charter/).

> [!IMPORTANT]
> Since November 2026 Rouvy's firewall asks programs to pass a browser check,
> so sign-in fails with "Rouvy's firewall refuses programs". The integration
> does not try to get around it. It works again once Rouvy lets it through; see
> [Rouvy's firewall](#rouvys-firewall).

## Requirements

- Home Assistant 2026.10 or newer.
- A Rouvy account with a password. If you only sign in with Google, Apple, or
  Facebook, set a password under **Security** on account.rouvy.com first.

## Installation (HACS)

1. In HACS, open **⋮ → Custom repositories** and add
   `https://github.com/mikejhill/home-assistant-rouvy` as an **Integration**.
2. Install **Rouvy** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Rouvy** and sign
   in with your Rouvy email and password.

If Rouvy later rejects the saved password, Home Assistant asks you to sign in
again. To change the stored password yourself, use **Reconfigure** on the
integration.

## Sensors

| Group | Sensors |
| --- | --- |
| Profile | Weight, Height, FTP (manual value, else Rouvy's estimate), Max heart rate, FTP source*, Units*, Name*, Country* (disabled by default) |
| Current week (all activity types) | Weekly distance, elevation, calories, ride time, activities, training score |
| Month / year to date | Monthly distance and ride time; yearly distance, elevation, and ride time |
| Last activity | Last activity (title), distance, duration, date |
| Challenges and events | Active challenges, Completed challenges, Upcoming events and Next event / Next event time (events you have joined) |
| Routes | Favorite routes (your favourites collection), Online riders on favorite routes |
| Career and social | Career level, Total XP, Achievements, Trophies, Friends, Online friends |
| Configuration* | Power zones, Heart rate zones, Connected apps, Active connected apps |

\* Diagnostic entities. Data refreshes every hour. If one section (for example
events) cannot be fetched, only its sensors are affected: they keep their last
value, or become unavailable if there is none.

## Actions

| Action | Fields |
| --- | --- |
| `rouvy.update_weight` | `weight` (kg) |
| `rouvy.update_height` | `height` (cm) |
| `rouvy.update_units` | `units` (`METRIC` / `IMPERIAL`) |
| `rouvy.update_settings` | `settings`: any of `weight`, `height`, `units` |
| `rouvy.update_profile` | `username`, `first_name`, `last_name`, `country`, `gender`, `date_of_birth`, `account_privacy` |
| `rouvy.update_timezone` | `timezone` (IANA name) |
| `rouvy.update_ftp` | `ftp_source` (`MANUAL` / `ESTIMATED`), `value` (W) |
| `rouvy.update_zones` | `zone_type` (`power` / `heartRate`), `zones` (increasing %) |
| `rouvy.update_max_heart_rate` | `max_heart_rate` (bpm) |
| `rouvy.register_challenge` | `slug` |
| `rouvy.register_event` / `rouvy.unregister_event` | `event_id` |

Query actions return data for use with `response_variable`:
`rouvy.get_profile`, `rouvy.get_events`, `rouvy.get_challenges`,
`rouvy.get_routes`, `rouvy.get_activities`, `rouvy.get_career`.

```yaml
action: rouvy.get_events
response_variable: rouvy
```

## Troubleshooting

| Message | Meaning |
| --- | --- |
| Rouvy did not accept this email and password | Wrong credentials, or a social-sign-in-only account without a password |
| Rouvy is temporarily blocking sign-in attempts | Too many attempts; wait a few minutes |
| Rouvy's firewall refuses programs such as Home Assistant | See [Rouvy's firewall](#rouvys-firewall) |
| Rouvy could not complete the sign-in | Rouvy's sign-in failed or changed; try later, then check for an update |

Debug logging:

```yaml
logger:
  logs:
    custom_components.rouvy: debug
```

Passwords and response bodies are never logged. **Download diagnostics** on the
integration page produces a redacted report for issues.

## Rouvy's Firewall

Only Rouvy can let the integration through, for example with a header or a
signing key for known programs. Whatever Rouvy assigns goes in one place: the
`signer` of `RouvyClientFactory` in
[`api.py`](https://github.com/mikejhill/home-assistant-rouvy/blob/main/custom_components/rouvy/api.py).
It receives every request, sign-in included, and returns it with the header or
signature added.

## Development

Python 3.14 and [uv](https://docs.astral.sh/uv/) are required.

```bash
uv sync
```

```bash
uv run poe check
```

`poe check` runs formatting, linting (including security rules and a
cyclomatic complexity limit), strict type checking, the full test suite with ≥95% branch coverage, and performance budgets. Other
tasks: `poe fix`, `poe contract` (live canary, no account),
`poe live` (read-only, needs `ROUVY_TEST_EMAIL` / `ROUVY_TEST_PASSWORD`).

Read [architecture](https://mikejhill.github.io/home-assistant-rouvy/architecture/), [testing](https://mikejhill.github.io/home-assistant-rouvy/testing/),
[releasing](https://mikejhill.github.io/home-assistant-rouvy/releasing/), and the [decision records](https://github.com/mikejhill/home-assistant-rouvy/blob/main/docs/adr) before
larger changes. Enable the pre-commit hook with
`git config core.hooksPath .githooks`. Changes to how Rouvy's website is called
belong in [codapact-rouvy](https://github.com/mikejhill/codapact-rouvy).

## License

[MIT](https://github.com/mikejhill/home-assistant-rouvy/blob/main/LICENSE)
