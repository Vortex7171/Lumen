# Lumen 0.4.1

**A local-first remote desktop app for Windows, Linux and macOS.**

Lumen is designed around a clean desktop library: save your computers once, connect directly over your LAN, and use your own rendezvous service plus TURN media-relay stack for internet connections.

## What's new in 0.4.1

- Live in-session menu: switch display, resolution, frame rate and bitrate (up to 100 Mbps).
- New capture pipeline (GPU encoder or x264 through FFmpeg) with no viewer playout buffering.
- Full mouse and keyboard control, game mouse mode, shortcut buttons and clipboard transfer.
- One-step connect with Host ID and pairing code, online status for saved computers.
- Shared relay by default, your own relay, or LAN only.
- System audio loopback fixed. New logo, fonts and colour theme.

## Security

Video, audio, input and files travel over WebRTC (DTLS/SRTP). Both ends also prove they know the pairing code, or the device key derived from it, over the exact session description, so a relay cannot put itself in the middle (`lumen/e2e.py`). The relay still sees Host IDs, computer names, IP addresses and connection times.

## Relay setup for this build

The shared relay address is `OFFICIAL_RELAY_URL` in `lumen/config.py`.
To run a relay, use `deploy/bootstrap-vps.sh` (no domain required).

## Architecture

| Layer | Technology | Responsibility |
|---|---|---|
| Desktop UI | Electron, React, TypeScript | Complete desktop workspace, navigation, device library, host controls and preferences |
| Control plane | Python, FastAPI | Pairing policy, saved devices, configuration, host lifecycle, trusted devices and signalling integration |
| Streaming (current) | WebRTC, aiortc, browser WebRTC client, FFmpeg | Screen/audio capture, encoding, ICE connectivity, encrypted media and input channel |
| Native engine (next milestone) | C++ planned | Platform capture, low-latency media pipeline and native input behind a versioned IPC boundary |

**Important:** Lumen 0.3.2 is a real Electron/React desktop rebuild, but the production streaming path is still the existing WebRTC/aiortc implementation. This release does not claim a finished C++ streaming engine. Replacing capture and transport safely is a separate milestone described in [native/README.md](native/README.md).

## Features

- Account-free device pairing. Enter the pairing code shown by the host once. Lumen issues a unique token for that device; the host can view and revoke paired devices.
- Direct local-network WebRTC sessions that do not need a relay.
- Internet sessions through your own rendezvous service and coturn TURN relay. ICE tries direct UDP first; TURN is the fallback when direct connectivity cannot be established.
- Hardware H.264 encoding options for NVIDIA NVENC, Intel Quick Sync, AMD AMF, Linux VAAPI and Apple VideoToolbox, with automatic probing and software fallback.
- Optional system-output audio streaming, with viewer mute and volume controls.
- Media diagnostics and connection statistics.
- Remote keyboard and mouse input remains off by default and requires host opt-in.
- One viewer per host in the current media implementation.

This is an early release, not yet a feature-equivalent replacement for Parsec or Moonlight. Automatic bitrate adaptation, microphone passthrough, virtual displays, multiple concurrent viewers, AV1/HDR and a custom QUIC transport are not included.

## Downloads

Open [Lumen Releases](https://github.com/Vortex7171/Lumen/releases).

The 0.3.2 release packages the Electron desktop app for supported platforms and standalone signalling relay executables.

## First run

### Windows

Extract the matching `Lumen-0.3.2-win-x64.zip` package and launch `Lumen.exe`.

### Linux

Extract `Lumen-0.3.2-linux-x64.tar.gz` and launch `./lumen-desktop` from the extracted directory. The Linux package is built on Ubuntu 22.04 and targets Ubuntu 22.04 and newer.

### macOS

Extract the matching `Lumen-0.3.2-mac-arm64.zip` or `Lumen-0.3.2-mac-x64.zip` package and open `Lumen.app`. The preview packages may be unsigned and macOS may ask you to approve the app.

## Add and connect to a computer

1. On the computer you want to share, open Lumen and go to **This computer**.
2. Set your relay URL in **Settings** when you want internet connections, then start hosting.
3. Copy the pairing code and Host ID shown on **Host this PC**.
4. On your client computer, choose **Add computer**. For a LAN connection, enter the host's local address, such as `http://192.168.1.20:47821`. For internet connections, use your relay's HTTPS address and enter the Host ID.
5. Connect and enter the pairing code once. Lumen remembers that device with its own token. Later connections from that app profile do not need the code again.

The host's **Trusted devices** list shows paired devices and lets you revoke them. Revoking a device immediately invalidates its saved token.

No Lumen account or public account service is required. The saved-computer list and device tokens stay on that computer.

## LAN versus internet

**LAN:** Add the host's local URL. Media travels directly between the two computers; no VPS or TURN server is needed.

**Internet:** Both computers connect outbound to your own Lumen VPS rendezvous URL over HTTPS/WSS. The VPS exchanges WebRTC offer/answer and ICE information. WebRTC tries a direct UDP path first. When that succeeds, media goes directly between the computers and does not pass through your VPS. If NATs or firewalls prevent a direct path, clients use coturn TURN on your VPS as the fallback. TURN forwards encrypted WebRTC media packets, so relayed sessions consume VPS bandwidth.

The public STUN endpoints are only for address discovery. They do not carry Lumen media and are not your signalling or TURN relay.

### Deploy the VPS relay

For a Linux VPS with Docker Engine and the Docker Compose plugin:

1. Point a DNS `A` record for your relay hostname at the VPS public IPv4 address. Add an `AAAA` record too when your VPS has working public IPv6.
2. Open the firewall for TCP 80 and 443, TCP+UDP 3478, and UDP 49160–49660. Keep SSH open.
3. Run:

```bash
cd deploy
sudo ./bootstrap-vps.sh
```

The script creates a private `.env` file with strong random TURN and signalling secrets, builds Lumen rendezvous, and starts Caddy plus coturn.

Set `LUMEN_RELAY_URL=https://your-relay-hostname` in the host's Settings, enable hosting, and connect using the Host ID and pairing code.

By default, Lumen is direct-first (`FORCE_MEDIA_RELAY=0`). Your VPS handles pairing/signalling, and TURN carries media only when direct UDP connectivity cannot be established. Set `FORCE_MEDIA_RELAY=1` only when you intentionally want all media to pass through your VPS.

## Development

Requirements: Python 3.11+, Node.js 22+, npm.

Install Python dependencies from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e '.[input,test,build,desktop]'
```

Run the desktop app in development mode:

```bash
cd desktop
npm install
npm run dev
```

The Electron main process launches `lumen.desktop_service` with a random one-time API token. The Python service starts on a random loopback port and exposes only the desktop control-plane routes.

Build the bundled Python service before packaging:

```bash
# From the repository root
pyinstaller --clean --noconfirm service.spec
# Windows creates dist/Lumen-Service.exe; Linux/macOS create dist/Lumen-Service.
```

Copy that executable into `desktop/resources/backend/` and run the matching Electron builder command:

```bash
# Windows
cp dist/Lumen-Service.exe desktop/resources/backend/
cd desktop
npm install
npm run dist:win
```

For Linux or macOS, copy `dist/Lumen-Service` and use `npm run dist:linux` or `npm run dist:mac`. The GitHub Actions workflow performs these steps on native platform runners.

The standalone signalling relay can still be built with:

```bash
pyinstaller --clean --noconfirm relay.spec
```

## Current limitations

- The shared relay address must be set at build time.
- System speaker loopback is supported through SoundCard; availability depends on OS audio backend and permissions. Microphone streaming is not included.
- Hardware H.264 encoding requires an FFmpeg build that includes the relevant encoder. Automatic mode falls back to software when an encoder is unavailable.
- Automatic LAN discovery and UPnP are not implemented.
- Symmetric NAT and restrictive firewalls can prevent direct connectivity; the configured TURN relay is then required.
- Automatic bitrate adaptation, microphone passthrough, gamepads, HDR/AV1 and multiple viewers are not implemented.
- The desktop session still uses the existing WebRTC viewer and aiortc host pipeline. The native C++ media engine is planned, not shipped in this release.
- macOS packages are unsigned previews and require Screen Recording permission for hosting.
- Direct LAN pairing uses local WebSocket signalling. Use it only on a network you trust. For internet use, configure HTTPS/WSS on your own VPS relay.

## Security

- WebRTC media uses DTLS-SRTP encryption.
- New devices must present the host pairing code once. The host stores a keyed digest of each device token, not the token itself.
- Device tokens can be revoked by the host.
- The private Electron-to-Python API binds to loopback and requires a cryptographically random per-launch token.
- Remote keyboard and mouse input is off by default and requires explicit host opt-in.
- Internet signalling should always use HTTPS/WSS. Do not expose a development relay directly to the public internet.

Lumen is early-stage software. Test it on trusted networks and review the source before exposing a host or relay to the internet.
