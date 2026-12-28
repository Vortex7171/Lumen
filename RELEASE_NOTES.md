# Lumen 0.7.0

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-Setup-0.7.0.exe`: run it. Updates itself from now on |
| Windows app, no install | `Lumen-0.7.0-win-x64.zip` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.7.0-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.7.0-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## New in 0.7.0

Works with 0.6.0 computers and relays; no re-pairing and no relay update needed. Update the computer being controlled as well as the viewer.

- Fixed the camera spinning in games. When the other computer hides its cursor, Lumen captures your mouse and sends movement instead of positions.
- Smoother aiming: raw mouse input where available, no frame delay, a game mouse speed slider, and real relative movement on Linux.
- Keys send hardware scan codes on Windows hosts, which more games need.
- New layout: your computers as screen tiles, with this computer's Host ID and code alongside.
- Check for updates from Settings.
