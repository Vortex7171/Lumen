# Lumen 0.1.0 — first two-computer test

## Local network test

1. Download the matching Windows or Linux host archive from the Lumen GitHub Releases page.
2. Extract it and run `./Lumen host` on Linux or `.\\Lumen.exe host` in PowerShell on Windows.
3. Note the LAN URL and temporary access code printed by the host.
4. From a second computer on the same Wi-Fi/Ethernet network, open the LAN URL in a modern browser.
5. Enter the access code and choose the direct connection option.
6. Confirm the stream appears, then test a few display resolutions and window sizes.

## Remote network test

1. Deploy a relay with the instructions in README.md.
2. Configure the host with `--relay https://YOUR_RELAY_DOMAIN`.
3. From a separate internet connection, open the relay URL and connect using the printed Host ID and access code.
4. Check whether a direct ICE route is negotiated; then test again with TURN enabled.

## Report with each test

- Host OS/version and GPU.
- Client OS/browser and GPU.
- Connection route (LAN, direct internet or TURN).
- Resolution, approximate FPS and subjective latency.
- Whether audio is absent (expected in 0.1.0) and whether remote input was enabled.
- Any host/client logs around the failure.

## Useful environment options

- `LUMEN_RELAY_URL=https://relay.example.com` — configure the rendezvous service.
- `LUMEN_NO_BROWSER=1` — do not open the local viewer automatically.
- `LUMEN_MAX_WIDTH=1920` — maximum encoded video width.
