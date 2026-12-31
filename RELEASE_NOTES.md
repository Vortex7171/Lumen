# Lumen 0.9.1

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-Setup-0.9.1.exe`: run it. Updates itself from now on |
| Windows app, no install | `Lumen-0.9.1-win-x64.zip` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.9.1-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.9.1-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## Fixed in 0.9.1

- Direct connections: the desktop viewer now sends its real network addresses, including IPv6, which helps hole punching.
- The relay now accepts connections over IPv6 as well as IPv4.
- Linux host: clicking or scrolling in a game no longer spins the camera.
- Pressing a second mouse button while one is held (such as right click while mining) now works.
- Linux host with an NVIDIA card: every FFmpeg is now tried before falling back to software encoding, and the encoder name says what is missing. Run `sudo apt install ffmpeg` on the computer being controlled.
- Relay installer keeps your starting port (`min-port`) when you update.

Update both computers and your relay.
