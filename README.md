# Lumen

**A local-first remote desktop app for Windows, Linux and macOS.**

Lumen is designed to feel simple: save your computers once, connect directly on your LAN when possible, and use a rendezvous service plus TURN fallback for internet connections.

## What is in 0.2.2

- Native desktop shell with a saved-computer library, connection screen and host settings.
- Embedded WebRTC viewer using Qt WebEngine.
- Optional host mode in Settings. The same desktop app can be a client, a host, or both.
- Account-free pairing: enter the pairing code shown by the host once. Lumen issues a unique token for that device; the host can view and revoke paired devices.
- Direct local-network WebRTC sessions.
- Internet rendezvous signalling and optional coturn TURN credentials. The relay forwards signalling; normal video media is not sent through the rendezvous service.
- Standalone Windows and Linux relay server executables, plus the existing Docker deployment.
- Windows, Linux, macOS Apple Silicon and macOS Intel desktop build jobs.

This is an early engineering preview, not yet a feature-equivalent replacement for Parsec or Moonlight. It currently supports one viewer per host, video-only streaming and software WebRTC encoding.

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

**Internet:** Use your own rendezvous relay. Lumen attempts a direct WebRTC path first. When the network prevents a direct path, the client can use TURN if it is configured on the relay deployment. The signalling service alone is not a media relay.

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

Set `RELAY_CODE_PEPPER` to a long random secret and configure `TURN_HOST`, `TURN_SHARED_SECRET` and `TURN_REALM` if you have a separate coturn server. The standalone relay executable provides signalling and the browser client; it does not replace coturn. Put HTTPS/WSS in front of the relay before exposing it to the internet.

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
- Audio capture and playback are not implemented.
- Video encoding is software-based; NVENC, VAAPI, Intel Quick Sync and VideoToolbox acceleration are future work.
- Automatic LAN discovery and UPnP are not implemented.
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
