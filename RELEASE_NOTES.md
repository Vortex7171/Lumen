# Lumen 0.2.1 — desktop trust and management hardening

## Fixed and improved

- Complete the account-free first-pairing flow for both direct LAN sessions and relay-routed sessions.
- Persist a separate random trust token for each paired client device.
- Show paired devices in the host app and allow the host to revoke them.
- Keep trusted-device administration inside the desktop process; it is no longer exposed through the LAN-facing host HTTP API.
- Make trust-store writes and lookups safe between the desktop UI thread and the host networking thread.
- Keep the saved-computer library and persistent client profile local to each client installation.

## Included

- Native desktop shell for Windows, Linux, Apple Silicon macOS and Intel macOS.
- One app can act as a client, a host, or both.
- Standalone Windows and Linux signalling relay executable builds.
- WebRTC viewer embedded in Qt WebEngine.
- Direct LAN streaming and relay-assisted internet signalling.

## Still to come

- Audio capture and playback.
- NVENC, VAAPI, Intel Quick Sync and VideoToolbox hardware encoding.
- Automatic LAN discovery and UPnP.
- Adaptive bitrate, multiple viewers and a fully native video renderer.
- Public Lumen relay service.

The media path remains WebRTC with DTLS-SRTP. The internet relay forwards signalling; it does not carry normal video media. Direct-LAN signalling uses WebSocket and should be limited to trusted local networks. This is a development preview; test on real devices before relying on it.
