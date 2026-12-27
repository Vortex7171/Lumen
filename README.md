# Lumen 0.4.0

**A local-first remote desktop app for Windows, Linux and macOS.**

Lumen is designed to feel simple: save your computers once, connect directly over your LAN, and use your self-hosted rendezvous plus TURN media-relay stack for internet connections.

## What's new in 0.4.0

- A complete Electron + React + TypeScript desktop application with a new device library, overview, connection flow, host controls and preferences.
- A secure Electron main/preload boundary. The renderer does not receive Node.js access or the local backend secret.
- A separately packaged Python control backend for device storage, configuration, host lifecycle, pairing and local service management.
- The existing WebRTC viewer is integrated into the desktop session window, retaining pairing tokens, direct LAN sessions, TURN fallback, audio controls, remote input permissions and connection statistics.
- Dedicated Electron packaging for Windows, Linux and macOS, with the Python backend shipped as a private sidecar.
- The existing Python/aiortc + FFmpeg streaming engine is retained for this migration so the new shell does not regress working connections.

The 0.4.0 desktop UI is a major application-shell rewrite. Streaming remains an early cross-platform implementation and is not yet feature-equivalent to Parsec or Moonlight. The native C++ media engine is a planned next stage, not part of this release.

## Existing connectivity and host features

- A Home overview, clearer navigation, persisted host preferences and saved-device summaries.
- Original Lumen SVG, PNG and Windows ICO branding, plus a Linux desktop-entry installer.
- WebRTC diagnostics for FPS, received bitrate, RTT, jitter, packet loss, decode time, resolution and selected route.
- Direct-first ICE connectivity with IPv4/IPv6 candidate support, UDP NAT-traversal checks and a self-hosted TURN fallback.
- Configurable TURN credentials for operators who already run a TURN provider, although the recommended deployment is your own VPS.
- A one-retry recovery attempt after a failed WebRTC session.
- A self-hosted signalling and coturn deployment with generated secrets, health reporting and VPS setup instructions.

The desktop shell is Electron + React + TypeScript. The local control plane is Python. The current streaming implementation still uses aiortc/WebRTC and FFmpeg-backed H.264 capture; a native C++ streaming engine has not been implemented yet. Microphone passthrough, adaptive bitrate control, virtual displays, multiple concurrent viewers, AV1/HDR and a custom transport are not included.
## Downloads

Open [Lumen Releases](https://github.com/Vortex7171/Lumen/releases) and choose the package for your operating system:

| Download pattern | Platform |
|---|---|
| `Lumen-0.4.0-win-x64.zip` | Windows x64 |
| `Lumen-0.4.0-linux-x64.tar.gz` | Linux x64 |
| `Lumen-0.4.0-mac-arm64.zip` | Apple Silicon macOS |

The macOS build is an unsigned development build unless a signing certificate is configured for the release workflow.

## First run

### Windows
Extract the Windows ZIP and launch `Lumen.exe`.

### Linux
Extract the archive and launch the `Lumen` executable from the extracted folder.

### macOS
Extract the ZIP and open `Lumen.app`. Grant Screen Recording permission when macOS asks if you intend to host.

## Add and connect to a computer

1. On the computer you want to share, open Lumen and go to **Settings**.
2. Enable **Allow this computer to host connections**.
3. Open **Host this PC** and copy the pairing code. For internet connections, also copy the Host ID shown beside it.
4. On your client computer, choose **Add computer**. For a LAN connection, use the host's local address, such as `http://192.168.1.20:47821`. For an internet connection, use your relay's HTTPS address and paste the Host ID.
5. Connect and enter the pairing code once. Lumen remembers that device with its own token. Later connections from that app profile do not need the code again.

The host's **Trusted devices** list shows paired devices and lets you revoke them. Revoking a device immediately invalidates its saved token.

No Lumen account or public account service is required. The saved-computer list and device tokens stay on that computer.

## LAN versus internet

**LAN:** Add the host's local URL. Media travels directly between the two computers; no VPS or TURN server is needed.

**Internet:** Both computers connect to your own Lumen VPS rendezvous URL over HTTPS/WSS. The VPS exchanges the WebRTC offer/answer and ICE information. WebRTC then tries a direct UDP path first: STUN discovers mapped addresses and ICE connectivity checks attempt UDP hole punching. When that succeeds, video/audio media goes directly between the computers and does not pass through your VPS. If the NATs or firewalls prevent a direct path, the clients use the coturn TURN service on your VPS as the fallback. TURN forwards encrypted WebRTC media packets, so relayed sessions consume your VPS bandwidth.

The public STUN endpoints in the default configuration are only for address discovery. They do **not** carry Lumen media and are not your signalling or TURN relay. There are no third-party free TURN relay credentials or shared public media relays bundled with Lumen. The signalling service and TURN relay are intended to run on your VPS.

### Deploy the VPS relay

For a Linux VPS with Docker Engine and the Docker Compose plugin:

1. Point a DNS `A` record for your relay hostname at the VPS public IPv4 address. Add an `AAAA` record too when your VPS has working public IPv6.
2. Open the firewall for TCP 80 and 443, TCP+UDP 3478, and UDP 49160–49200. Keep SSH open.
3. Run the setup script:

```bash
cd deploy
sudo ./bootstrap-vps.sh
```

The script creates a private `.env` file with strong random TURN and signalling secrets, builds the Lumen rendezvous service, and starts Caddy plus coturn. It uses your VPS for both signalling and TURN; no external relay account is needed. Caddy obtains HTTPS for the signalling hostname automatically.

Set `LUMEN_RELAY_URL=https://your-relay-hostname` on each host computer, enable hosting in Lumen, and connect using the Host ID and pairing code. Replace the hostname with the one you configured in DNS.

By default, Lumen is **direct-first** (`FORCE_MEDIA_RELAY=0`): your VPS handles pairing/signalling, and TURN only carries media when direct UDP connectivity cannot be established. Set `FORCE_MEDIA_RELAY=1` only when you intentionally want all media to pass through your VPS.

TURN runs in host-network mode so coturn can use the VPS network interfaces directly, including IPv6 where the host and firewall support it. For a VPS provider that places the machine behind address translation, set `TURN_EXTERNAL_IP` in `deploy/.env` to the provider's public address mapping and restart the stack. A provider's “unlimited traffic” label does not guarantee a particular throughput or latency; relayed video is limited by VPS CPU/network capacity and the plan's fair-use terms.

Check the deployment with:

```bash
docker compose ps
docker compose logs -f relay turn caddy
curl https://your-relay-hostname/api/health
```

The health response reports whether TURN credentials are configured and whether the relay is direct-first or TURN-only. It does not expose secrets.

## Development build

Requirements: Python 3.11+, Node.js 22.12+ and npm.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e '.[input,test,build,desktop]'
cd desktop-app
npm install
npm run dev
```

Create the production renderer and Electron main-process build with `npm run build`. The release workflow first packages `electron_backend.spec` with PyInstaller, then includes that backend sidecar in the Electron app archive.

The older PySide6 window is retained only as a legacy development entry point. Install the `legacy-ui` extra to run `python run_desktop.py`.

## Current limitations

- No public Lumen relay is operated by this repository.
- System speaker loopback is supported through SoundCard; availability depends on the operating system's audio backend and permissions. Microphone streaming is not included.
- Hardware H.264 encoding requires an FFmpeg build that includes the relevant encoder (for example `h264_nvenc`, `h264_qsv`, `h264_amf`, `h264_vaapi` or `h264_videotoolbox`). The Media Check reports which encoders the current FFmpeg build contains; actual driver/device initialization is tested when a stream starts. Automatic mode falls back to software when an encoder is unavailable.
- Automatic LAN discovery and UPnP are not implemented.
- UDP hole punching is attempted through WebRTC ICE. Symmetric NAT and restrictive firewalls can prevent direct connectivity, in which case the configured TURN relay is required. A STUN server alone cannot relay media.
- Adaptive bitrate, microphone passthrough and multiple concurrent viewers are not implemented yet.
- The Electron app currently embeds the existing WebRTC viewer for streaming; it is not yet a fully native C++ GPU-rendered client.
- macOS packages are unsigned previews and require Screen Recording permission for hosting.
- Direct LAN pairing currently uses local WebSocket signalling. Use it only on a network you trust. For internet use, configure HTTPS/WSS on your own VPS relay.

## Security

- WebRTC media uses DTLS-SRTP encryption.
- New devices must present the host pairing code once. The host stores only a keyed digest of each device token, not the token itself.
- Device tokens are stored in the desktop app's persistent embedded Chromium profile and can be revoked by the host.
- Remote keyboard and mouse input is off by default and requires explicit host opt-in.
- Internet signalling should always use HTTPS/WSS. Do not expose the development relay directly to the public internet without TLS, rate limiting, monitoring and a security review.

## Tests

```bash
python -m pip install -e '.[test]'
python -m compileall -q lumen
pytest -q
```

Real-world streaming still needs testing between physical devices and across different desktop environments, graphics drivers and NAT types.

## License

GNU GPL v3. See [LICENSE](LICENSE).
