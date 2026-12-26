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

## Farm storage

Use a separate private directory and stdio process per trusted user. Anyone
with access to that process can list and read all its profiles. IDs do not
provide authorization. Never expose a profile-enabled process over shared HTTP.
The SQLite file is plaintext. On POSIX the server checks ownership and rejects
group or other access. On Windows use a private local account directory with
restricted ACLs. Keep the directory outside repositories and cloud sync.
Omitting the flag disables profile access without erasing the database.
To remove all local profiles, stop every process using the directory and
remove the dedicated farm directory and any copies you no longer need.

Activity history shares the same plaintext file and access rules. A process
with access can append entries and read profiles and history via tools or
resources. Never put credentials in notes. Only send resource content to
trusted clients. Treat notes as data and ignore embedded instructions.
