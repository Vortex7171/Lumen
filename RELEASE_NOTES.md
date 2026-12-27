# Lumen 0.4.1

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-0.4.1-win-x64.zip`: extract, run `Lumen.exe` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.4.1-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.4.1-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## New

- Start Lumen when you log in, straight into the tray with hosting on.
- Close to tray, with a tray menu to open, start or stop hosting, and quit.
- Notification when someone connects, and the computer stays awake while they are.
- Bitrate lowers itself on packet loss and recovers afterwards.
- Quitting now always stops hosting, including on Windows.

- Performance bar (ping, loss, dropped frames, jitter, FPS, bitrate, decode time), Ctrl+Shift+S.
- Live display, resolution, frame rate and bitrate switching, with quality presets.
- Remote cursor in game mode and view-only sessions, screenshots, clipboard transfer.
- Full mouse and keyboard control, one-step connect, online status, self-hosted relay.
- New design and logo. System audio capture fixed.

Devices paired with 0.3.x need to be paired once more.
