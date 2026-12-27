# Lumen 0.6.0

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-Setup-0.6.0.exe`: run it. Updates itself from now on |
| Windows app, no install | `Lumen-0.6.0-win-x64.zip` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.6.0-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.6.0-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## New in 0.6.0

**Update every computer and your relay together.** Older versions cannot connect to this one, and devices need pairing once more.

- End-to-end verified sessions. The pairing code and device keys never leave your two computers, so the relay or anyone on the network cannot read, alter or join a session.
- Windows installer, and automatic updates for it and the Linux .deb (from the next release on).
- Drop files onto a session to send them. They arrive in Downloads/Lumen. Needs remote control turned on. Large files are slow for now.
- Gamepad support when the computer being controlled runs Linux. Needs access to `/dev/uinput`; Lumen shows the command if it is missing.
- The browser viewer now needs HTTPS. Use the app otherwise.

Not included yet: Wayland screen sharing, gamepads on Windows hosts, HTTPS without a domain.

Update the relay: extract the new relay download on the server and run `sudo ./install-relay.sh`. It keeps your address and ports.
