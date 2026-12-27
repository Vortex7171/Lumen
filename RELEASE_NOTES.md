# Lumen 0.5.0

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-0.5.0-win-x64.zip`: extract, run `Lumen.exe` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.5.0-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.5.0-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## New in 0.5.0

- The shared relay address is built in, so there is nothing to set up.
- Computers hosting on your network show up by themselves. Pairing still needs the code.
- A pairing code works once, then a new one is made. Paired devices stay paired.
- Fixed the relay installer on container VPSs (TURN server failed to start). New `TURN_MAX_PORT` option.

Sharing a computer through the built-in relay uses plain HTTP for setting up connections; only use it on networks you trust until it has HTTPS.
