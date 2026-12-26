# Lumen 0.2.0 — native desktop preview

## New

- Native Lumen desktop shell for Windows, Linux and macOS, with a saved-computer library.
- Host mode can be enabled from Settings; the same application can connect and host.
- A per-device trust model: pair with the host code once, persist a unique device token, view paired devices on the host and revoke them.
- The existing WebRTC viewer is embedded in Qt WebEngine.
- Standalone Windows and Linux signalling relay executables.
- GitHub Actions release builds for Windows, Linux, Apple Silicon macOS and Intel macOS.

## Security and pairing

- Host pairing codes persist across host restarts unless explicitly overridden.
- The host stores only keyed hashes of device tokens; plaintext tokens remain in the client profile.
- Remote input remains disabled by default.
- Use HTTPS/WSS for internet-facing relay signalling. The direct-LAN signalling endpoint is plain WebSocket in this preview and should only be used on a trusted network.

## Still to come

- Audio capture and playback.
- NVENC, VAAPI, Intel Quick Sync and VideoToolbox hardware encoding.
- Automatic LAN discovery and UPnP.
- Adaptive bitrate, multiple viewers and a fully native video renderer.
- Public relay service.

This is a development preview. Test on real devices before relying on it.
