# Security Policy

## Supported Versions

This is a personal project maintained by one person, released as-is under
AGPL-3.0. There are no numbered releases or LTS branches — `main` is the only
supported version.

## Known, intentional security tradeoffs

The API ships with **no application-level authentication** by design — it's
built for a single-user instance reachable only over a private network (e.g.
a Tailscale/VPN-only deployment), not for exposure on the open internet. This
is documented, not an oversight: see `docs/superpowers/OPEN-FINDINGS.md` §1
for the reasoning. If you deploy this somewhere reachable by others, put it
behind your own auth layer (reverse proxy, VPN, etc.) first.

## Reporting a Vulnerability

Please do **not** open a public issue for a security vulnerability. Instead,
use GitHub's private reporting: **Security tab → Report a vulnerability** on
this repository. That opens a private advisory visible only to you and the
maintainer.

Expect an initial response within a few days. This is a side project
maintained in spare time, so please be patient — but every report will be
read and taken seriously.
