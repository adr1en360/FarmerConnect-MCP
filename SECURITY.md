# Security

Use GitHub's private vulnerability reporting option under Security if available.
Otherwise contact the maintainer privately via the contact details on
[the maintainer profile](https://github.com/adr1en360). If no private channel
is listed, request one in an issue without disclosing details.

Include the affected revision, impact and redacted reproduction steps.
Never include real API keys, precise farm locations or raw HTTP traces.

Older versions used a persistent HTTP cache. Review old location_cache.sqlite
files and logs privately. Rotate any exposed LocationIQ credential.
Use the server locally over stdio and keep .env out of version control.
