# Lumen

**Local-first remote desktop streaming.** Lumen is designed around a simple rule: use the fastest path available and keep the connection experience easy.

- **LAN first:** connect directly over the local network. No account or external server is required.
- **Internet P2P:** use a rendezvous service to exchange WebRTC connection details; media travels directly when the network permits it.
- **TURN fallback:** if a direct route cannot be established, use a TURN relay. The signalling server does not carry normal media traffic.

Lumen 0.1.0 is an early engineering preview. The host/client connection path is implemented, but this is not yet feature-equivalent to Parsec or Moonlight. It currently provides one viewer per host, video-only streaming, software WebRTC encoding and a browser/PWA client. Native desktop GUI clients, hardware encoders, audio, adaptive bitrate, automatic LAN discovery and UPnP are future work.

## What works in this preview

- Windows, Linux and macOS host code using MSS screen capture (macOS requires Screen Recording permission; Linux is best supported on X11/Xorg).
- Cross-platform browser/PWA viewer.
- WebRTC media transport with DTLS-SRTP encryption.
- Direct local sessions without a rendezvous or TURN server.
- Internet rendezvous signalling plus optional coturn REST credentials for TURN fallback.
- Self-hosted relay deployment using Docker Compose, Caddy and coturn.
- View-only by default. Remote keyboard/mouse input requires explicit host-side `--allow-input` and client-side Control toggle.
- GitHub Actions builds Windows and Linux host executables and the self-hosted relay release assets.

## Download the latest release

Open the [Lumen Releases](https://github.com/Vortex7171/Lumen/releases) page and download:

| Asset | Use |
|---|---|
| `Lumen-windows-x86_64.zip` | Windows host executable |
| `Lumen-linux-x86_64.tar.gz` | Linux host executable |
| `Lumen-self-hosted-relay.tar.gz` | Docker Compose deployment source for your own relay |
| `Lumen-relay-image-linux-amd64.tar.gz` | Prebuilt Linux AMD64 relay container image |

The browser client is included in both the host and relay. There is no separate native client installer in 0.1.0; connect from another computer using a supported browser.

## Quick start — local network, no relay server

### Linux

Download and extract `Lumen-linux-x86_64.tar.gz`, then run:

```bash
chmod +x Lumen
./Lumen
```

### Windows

Extract `Lumen-windows-x86_64.zip`, open PowerShell in that folder, then run:

```powershell
.\Lumen.exe host
```

The host prints its stable Host ID, a temporary 12-character access code and local URL(s). On the other device on the same network, open the `http://LAN-IP:47821` address in a current browser, enter the access code and choose **Connect directly to this computer**. Video travels directly between the devices over the LAN. The access code changes each time the host starts; share it only with people you trust.

For macOS, run the host from source with Python 3.11+ for this preview and grant Screen Recording permission to the terminal/Python process. A signed macOS binary is not part of the first release.

## Internet connection using your own relay

### 1. Prepare a VPS

Use a Linux VPS with a public IPv4 address, Docker Engine and Docker Compose v2. Point two DNS names at it:

- `relay.example.com` → VPS public IP (HTTPS signalling/client page)
- `turn.example.com` → VPS public IP (TURN UDP/TCP)

Allow inbound TCP 80/443, UDP/TCP 3478, and UDP 49160–49200. These are the defaults in the included compose file. If you change the TURN relay port range, change the firewall rules too.

### 2. Deploy the relay bundle

Download and extract `Lumen-self-hosted-relay.tar.gz`:

```bash
tar -xzf Lumen-self-hosted-relay.tar.gz
cd relay/deploy
cp .env.example .env
```

Generate two different secrets:

```bash
openssl rand -hex 32
openssl rand -hex 32
```

Put the first value in `TURN_SHARED_SECRET` and the second in `RELAY_CODE_PEPPER`. Set `DOMAIN`, `TURN_HOST`, and `TURN_EXTERNAL_IP`. For the included Docker network, `TURN_EXTERNAL_IP` is normally `YOUR_PUBLIC_IP/172.29.0.10` (the private side is the coturn container's static address).

Then start everything:

```bash
docker compose up -d --build
docker compose logs -f
```

Caddy obtains HTTPS certificates for `DOMAIN`. Make sure DNS, the VPS/provider firewall and the host firewall permit the ports above. Never deploy with the placeholder secrets.

### 3. Connect a host to your relay

On the computer being shared:

```bash
LUMEN_RELAY_URL=https://relay.example.com ./Lumen
```

On Windows PowerShell:

```powershell
$env:LUMEN_RELAY_URL = 'https://relay.example.com'
.\Lumen.exe
```

Alternatively, use the CLI option `--relay https://relay.example.com`. The host maintains an outbound WSS connection to the relay, so it does not need a manually configured inbound port forward.

### 4. Connect from another computer

Open `https://relay.example.com` in a browser, enter the Host ID and access code, then press **Connect**. The signalling service passes the WebRTC offer/answer; media is direct whenever possible. If a direct candidate pair cannot be formed, the TURN credentials allow WebRTC to try your coturn service.

## Remote input

Remote control is disabled by default. To permit it, start the host with:

```bash
./Lumen --allow-input
```

For internet use, include `--relay https://relay.example.com` as well. The bundled executable starts in host mode automatically; do not append the `host` subcommand. On the client, enable **Control** during a session. Host-side opt-in is mandatory; client-side opt-in alone cannot override it. Only enable input for people you trust. OS permissions may be required, and Wayland/macOS privacy controls can limit input support.

## Run the signalling service without Docker

The relay package only needs FastAPI and Uvicorn:

```bash
python -m pip install -r requirements-relay.txt
export TURN_HOST=turn.example.com
export TURN_SHARED_SECRET='your-turn-secret'
export RELAY_CODE_PEPPER='a-different-random-secret'
python -c 'from lumen.relay import run_relay; run_relay("0.0.0.0", 8787)'
```

Put a TLS reverse proxy in front of port 8787. Browsers on an HTTPS client page need WSS signalling.

## Build from source

Python 3.11 or newer:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e '.[input,test,build]'
python -m lumen.cli host
```

Build a standalone executable on the target operating system:

```bash
pyinstaller --clean --noconfirm lumen.spec
```

## Tests

```bash
python -m pip install -e '.[test]'
ruff check lumen tests
python -m compileall -q lumen
pytest -q
```

Unit tests cover host/relay signalling, access-code validation and TURN credential generation. A real cross-network media test still requires at least two physical devices and a reachable STUN/TURN setup.

## Current limitations and roadmap

- No public Lumen relay is deployed by this repository. A public service needs an operator, public DNS, TLS and ongoing TURN bandwidth; until one is deployed, use LAN mode or run your own relay.
- Audio capture/playback is not implemented yet.
- Video encoding is currently software-based; NVENC, VAAPI, Intel Quick Sync and VideoToolbox acceleration are future work.
- There is no automatic LAN device discovery or UPnP port mapping in 0.1.0. Use the LAN URL printed by the host.
- STUN cannot solve every NAT configuration. TURN is required for some restrictive networks.
- 0.1.0 uses a browser client rather than a separately packaged native desktop client.

See [FIRST_TEST_CHECKLIST.md](FIRST_TEST_CHECKLIST.md), [ARCHITECTURE.md](ARCHITECTURE.md) and [RELEASE_NOTES.md](RELEASE_NOTES.md).

## Security

- WebRTC media uses DTLS-SRTP encryption.
- Internet signalling should use HTTPS/WSS behind the included Caddy TLS proxy.
- The rendezvous service stores only a keyed digest of each active host access code in memory; it does not store screen content.
- Access codes are temporary and should be shared out-of-band.
- This is an early prototype. Do not expose a large public service without abuse prevention, monitoring, operational hardening and security review.

## License

GNU GPL v3. See [LICENSE](LICENSE).
