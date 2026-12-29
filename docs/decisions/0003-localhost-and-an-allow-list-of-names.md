# 0003. Localhost, a list of names, and one rate limit

Date: 2026-12-29

**Situation.** The phone must reach the server from mobile data, and nobody else may.

**Choice.** The service listens on 127.0.0.1, which is not a setting. The owner publishes it inside the tailnet with `tailscale serve`. Requests must name an allowed host, which stops a web page in a browser on the server from reaching the port through a name of its own. A request that Tailscale marks as coming through Funnel is refused, so switching Funnel on by mistake opens nothing. The rate limit counts only requests with the right token: it is there for a Shortcut that runs in a loop. Everything arrives from 127.0.0.1, so a limit for each sender is not possible, and one that counted wrong tokens would let a stranger lock the owner out.

**Rejected.** Listening on the Tailscale address: it does not exist yet when the service starts at boot, and it changes the test "is it local" from one constant to a list. A public address with a password.

**Cost.** Without Tailscale on the phone there is no way in.
