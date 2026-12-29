# 0002. One token, stored only as a hash

Date: 2026-12-29

**Situation.** Shortcuts have no OAuth. The token lies in the Shortcut in plain text and travels with it through iCloud. Other programs, including coding agents, run on the server under the same user.

**Choice.** One random token of 256 bits in the `Authorization` header. The server keeps its SHA-256 in a file with mode 0600 outside every repository, and compares hashes in constant time. `new-token` prints the token once; whoever loses it makes a new one. The token can add to the inbox, ask the model and read the day. It cannot read what was sent, run anything or change anything that exists.

**Rejected.** A slow password hash: it protects guessable passwords, and this is not one. Trusting the identity headers of `tailscale serve`: any program on the server can send them to the port. One token per device: more to manage, and all devices belong to one person.

**Cost.** A leaked token has to be replaced on every device at once, and the service restarted.
