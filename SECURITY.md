# Security policy

## Supported versions

Only the latest version receives security fixes.

## Reporting a vulnerability

Please report security problems privately through GitHub:
[Report a vulnerability](https://github.com/Rdiger-36/GiggleScope/security/advisories/new)
(Security tab of this repository). Do not open a public issue for them.

A useful report includes:

- the affected version
- the affected file, address or setting
- how to reproduce it, and what an attacker gains

Reports that only point to a third-party dashboard or ask for a login elsewhere are closed without reply. The details belong in the report itself.

This is a hobby project maintained in spare time. You will usually get a first answer within a few days.

## Scope

GiggleScope sees all processes, command lines and logs of a server. It is meant to run behind a reverse proxy with HTTPS, never directly on the internet. Of particular interest are ways around the sign-in or the second factor, stored credentials that can be read or sent elsewhere, credentials that show up unmasked, and anything that changes the server although GiggleScope only reads.

Findings about the reverse proxy, the login service or a connected service belong with those projects.
