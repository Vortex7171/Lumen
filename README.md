# Lumen 0.3.0 preview

**A local-first remote desktop app for Windows, Linux and macOS.**

Lumen is designed to feel simple: save your computers once, connect directly over your LAN, and use your self-hosted rendezvous plus TURN media-relay stack for internet connections.

## What's new in 0.3.0 preview

- Native desktop shell with a saved-computer library, connection screen and host settings.
- Embedded WebRTC viewer using Qt WebEngine.
- Optional host mode in Settings. The same desktop app can be a client, a host, or both.
- Account-free pairing: enter the pairing code shown by the host once. Lumen issues a unique token for that device; the host can view and revoke paired devices.
- Direct local-network WebRTC sessions that do not need a relay.
- Internet sessions that can force media through a TURN relay deployed alongside the rendezvous service. TURN forwards the encrypted WebRTC media packets.
- Hardware H.264 encoding options for NVIDIA NVENC, Intel Quick Sync, AMD AMF, Linux VAAPI and Apple VideoToolbox, with automatic probing and software fallback.
- Optional system-output audio streaming, with viewer mute and volume controls.
- A Media Check in Settings that reports detected FFmpeg hardware encoders and the default audio output device.
- Standalone Windows and Linux rendezvous executables, plus a Docker deployment that includes coturn for media relay.
- Windows, Linux, macOS Apple Silicon and macOS Intel desktop build jobs.

This is an early engineering preview, not yet a feature-equivalent replacement for Parsec or Moonlight. It currently supports one viewer per host. Hardware encoding and system-audio capture are newly added and need real-device testing across drivers and operating systems. This is a test preview, not a feature-complete replacement for Moonlight or Parsec.

## Current development branch improvements

The unreleased `feature/lumen-product-polish` branch adds a Home overview, clearer Home/Devices/Host/Settings navigation, automatically persisted host preferences, and a last-opened-device summary. It also introduces the Lumen SVG brand mark, PNG icon sizes from 16×16 through 512×512, a Windows ICO, a Linux desktop-entry installer, and a branded PWA manifest.

The streaming diagnostics overlay now reports FPS, received bitrate, round-trip time, jitter, packet loss, average decode time, frame dimensions, selected route and connection state. Internet ICE now prefers a direct peer-to-peer path and keeps TURN available as fallback; set `FORCE_MEDIA_RELAY=1` to require TURN.

Install the source-tree Linux launcher after installing Lumen with its desktop extra:

```bash
sh packaging/linux/install-desktop.sh
```

This branch does not yet implement every item in the long-term product roadmap. In particular, it does not add microphone streaming, adaptive bitrate, virtual displays, multiple concurrent viewers, automatic LAN discovery, native Windows capture/input, AV1/HDR, or a new custom QUIC transport. The existing WebRTC transport, host capture pipeline, and trust model are retained.

## Downloads

Open [Lumen Releases](https://github.com/Vortex7171/Lumen/releases).

| Download | Platform |
|---|---|
| `Lumen-windows-x86_64.zip` | Windows desktop app |
| `Lumen-linux-x86_64.tar.gz` | Linux desktop app |
| `Lumen-macos-arm64.zip` | Apple Silicon Mac app |
| `Lumen-macos-x86_64.zip` | Intel Mac app |
| `Lumen-relay-windows-x86_64.zip` | Standalone Windows signalling relay |
| `Lumen-relay-linux-x86_64.tar.gz` | Standalone Linux signalling relay |

The first macOS packages are unsigned development previews. The native app requires macOS Screen Recording permission when hosting.

## First run

### Windows

Extract `Lumen-windows-x86_64.zip` and launch `Lumen.exe`.

### Linux

Extract the archive and launch:

```bash
tar -xzf Lumen-linux-x86_64.tar.gz
./Lumen
```

### macOS

Extract the matching Mac archive and open `Lumen.app`. Grant Screen Recording permission when macOS asks, if you intend to host.

## Add and connect to a computer

1. On the computer you want to share, open Lumen and go to **Settings**.
2. Enable **Allow this computer to host connections**.
3. Open **Host this PC** and copy the pairing code. For internet connections, also copy the Host ID shown beside it.
4. On your client computer, choose **Add computer**. For a LAN connection, use the host's local address, such as `http://192.168.1.20:47821`. For an internet connection, use your relay's HTTPS address and paste the Host ID.
5. Connect and enter the pairing code once. Lumen remembers that device with its own token. Later connections from that app profile do not need the code again.

The host's **Trusted devices** list shows paired devices and lets you revoke them. Revoking a device immediately invalidates its saved token.

No Lumen account or public account service is required. The saved-computer list and device tokens stay on that computer.

## LAN versus internet

**LAN:** Add the host's local URL. WebRTC media goes directly between the two computers; a relay is not needed.

**Internet:** Use your own Lumen relay deployment with coturn. The rendezvous service handles device pairing and WebRTC negotiation. When `TURN_HOST` and `TURN_SHARED_SECRET` are configured, Lumen gathers direct ICE candidates first and uses TURN as a fallback by default. Set `FORCE_MEDIA_RELAY=1` to force internet media through the TURN server on your relay host. Video and audio remain end-to-end encrypted with WebRTC DTLS-SRTP. The standalone `Lumen-Relay` executable is the rendezvous/signalling process; it needs a TURN service such as coturn alongside it to forward media.

For a managed public TURN fallback, Lumen's rendezvous server also accepts provider-issued credentials through `TURN_URLS`, `TURN_USERNAME` and `TURN_CREDENTIAL`. Metered Open Relay advertises a free monthly allowance, but you must obtain your own credentials and respect its quota/terms. Example URL sets should be copied from the provider dashboard; do not commit credentials or bake a shared account key into the desktop app. These are provider TURN credentials only: Lumen continues to use its own rendezvous/signalling service. See [Metered Open Relay](https://www.metered.ca/tools/openrelay/).

IPv6 is supported by the WebRTC ICE path and the host now detects and displays usable IPv6 LAN addresses. To bind the local web host on IPv6, start it with `LUMEN_BIND=::` (or `lumen host --bind ::`) and allow the selected port through the host firewall. Use `[IPv6-address]:47821` URL notation. Binding to `::` behavior for IPv4-mapped connections depends on the operating system; use a separate IPv4 bind/listener if your OS keeps IPv6-only sockets. IPv6 availability still depends on the ISP, router and firewall.

There is no public Lumen relay service deployed by this repository. A public service needs an operator, public DNS, TLS, TURN bandwidth, monitoring and abuse controls.

## Self-host the signalling relay

### Windows server

Extract `Lumen-relay-windows-x86_64.zip`, open PowerShell in that folder, then run:

```powershell
.\Lumen-Relay.exe --bind 0.0.0.0 --port 8787
```

### Linux server

Extract `Lumen-relay-linux-x86_64.tar.gz`, then run:

```bash
tar -xzf Lumen-relay-linux-x86_64.tar.gz
chmod +x Lumen-Relay
./Lumen-Relay --bind 0.0.0.0 --port 8787
```

Set `RELAY_CODE_PEPPER` to a long random secret and configure `TURN_HOST`, `TURN_SHARED_SECRET` and `TURN_REALM` for coturn. The standalone executable provides rendezvous/signalling; run coturn on the same relay server (or on a reachable media-relay host) for internet video/audio transport. The Docker Compose deployment supports managed TURN credentials; to run the optional self-hosted coturn service, enable the `self-hosted-turn` profile. Put HTTPS/WSS in front of the rendezvous relay before exposing it to the internet.

The Docker Compose deployment in `deploy/` remains available and includes Caddy and coturn.

## Source build

Python 3.11 or newer:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e '.[input,test,build,desktop]'
python run_desktop.py
```

Build on the target OS:

```bash
pyinstaller --clean --noconfirm desktop.spec
pyinstaller --clean --noconfirm relay.spec
```

## Current limitations

- No public Lumen relay is operated by this repository.
- System speaker loopback is supported through SoundCard; availability depends on the operating system's audio backend and permissions. Microphone streaming is not included.
- Hardware H.264 encoding requires an FFmpeg build that includes the relevant encoder (for example `h264_nvenc`, `h264_qsv`, `h264_amf`, `h264_vaapi` or `h264_videotoolbox`). The Media Check reports which encoders the current FFmpeg build contains; actual driver/device initialization is tested when a stream starts. Automatic mode falls back to software when an encoder is unavailable.
- Automatic LAN discovery and UPnP are not implemented.\n- ICE direct connectivity uses host/server-reflexive candidates and attempts UDP hole punching; symmetric NAT and restrictive firewalls still require a working TURN provider. A STUN server alone cannot relay media.
- There is no adaptive bitrate or multi-viewer support yet.
- The desktop app embeds the current WebRTC viewer in Qt WebEngine; the transport and viewer are not yet a fully native GPU-rendered client.
- macOS packages are unsigned previews and require Screen Recording permission for hosting.
- Direct LAN pairing currently uses local WebSocket signalling. Use it only on a network you trust. For internet use, configure HTTPS/WSS on your relay.

## Security

- WebRTC media uses DTLS-SRTP encryption.
- New devices must present the host pairing code once. The host stores only a keyed digest of each device token, not the token itself.
- Device tokens are stored in the desktop app's persistent WebEngine profile and can be revoked by the host.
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
