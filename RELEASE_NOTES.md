# Lumen 0.8.0

## Downloads

| You want | File |
|---|---|
| Windows app | `Lumen-Setup-0.8.0.exe`: run it. Updates itself from now on |
| Windows app, no install | `Lumen-0.8.0-win-x64.zip` |
| Linux app (Debian, Ubuntu, Mint) | `Lumen-0.8.0-linux-amd64.deb` |
| Linux app (other) | `Lumen-0.8.0-linux-x64.tar.gz`: extract, run `./lumen-desktop` |
| Linux VPS relay | `Lumen-relay-linux-x86_64.tar.gz`: extract, run `sudo ./install-relay.sh` |

Sharing a Linux screen needs an X11 session (not Wayland). Clipboard transfer on Linux needs `xclip`.

## New in 0.8.0

Update the computer being controlled; that is where the changes are. No re-pairing and no relay update.

- New video sender written in Rust, so video no longer passes through Python.
- The screen is captured straight into the encoder (Desktop Duplication on Windows, X11 on Linux). NVIDIA and AMD on Windows can keep frames on the graphics card.
- Works with NVIDIA, Intel, AMD or no graphics card, choosing what works on your machine. If direct capture fails it uses the previous method.
- Less queueing before frames are sent.

The stats menu shows "direct capture" next to the encoder when the new path is in use.
