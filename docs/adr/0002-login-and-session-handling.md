# ADR 0002: Login and session handling

- Status: accepted
- Date: 2026-10-10, revised 2026-12-19

## Context

Rouvy moved interactive sign-in to an email-first flow on `account.rouvy.com`
(client-side Firebase, then `resources/auth`). The riders portal still accepts
a server-side form login at `login.data`, which validates the password with
Firebase and returns a form error on failure. Cloudflare in front of the
riders portal rejects generic HTTP library user agents, and since November 2026 it
answers other programs with a browser check too.

## Decision

- Keep the riders-portal form login: it is one request, needs no Firebase
  client, and is what the riders web app's own route serves. The coda's
  `AccountLogin` implements it.
- Send the coda's own user agent. Do not spoof a browser or solve a challenge.
- Report a firewall block as its own error, and leave one slot (`signer`) for
  the header or signature Rouvy may assign to known programs.
- When Rouvy accepts the password but starts no session, raise
  `RouvySessionError` instead of pretending the password is wrong.
- Never log response bodies of the login route (they echo the password).
- Keep the session in memory, one per config entry.

## Consequences

The integration does not work while Rouvy's firewall refuses it. If Rouvy
retires `login.data`, the canary fails and setup reports `auth_flow_changed`.
The fallback would be Firebase REST `accounts:signInWithPassword` followed by
`account.rouvy.com/resources/auth`.
