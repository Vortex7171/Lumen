# Lumen architecture

## Desktop application

- `desktop-app/src/renderer`: Electron renderer UI built with React and TypeScript. It owns navigation, device library screens, connection setup, host controls and settings.
- `desktop-app/src/main`: Electron main process. It creates the BrowserWindow, launches the packaged Python control backend, owns the local IPC secret and exposes a narrow allow-listed request bridge through the preload script.
- `desktop-app/src/main/preload.ts`: context-isolated bridge. Node integration stays disabled in the renderer.
- `lumen.electron_backend`: local Python control API bound to loopback. It manages device records, saved settings, media checks, host lifecycle and trusted-device revocation.
- `lumen.device_store`: atomic private per-user saved-computer library.

The local API is not a public network service. Electron generates a fresh high-entropy bearer secret on each launch and passes it to the backend process. The renderer can request only the declared `/api/v1/` routes through IPC; it never reads the bearer secret.

## Streaming engine today

- `lumen.host`: local HTTP/WebSocket host, pairing and trust checks, WebRTC peer lifecycle and optional remote input.
- `lumen.capture`: MSS screen capture, FFmpeg-backed hardware H.264 encoders, aiortc software fallback and SoundCard system-output audio.
- `lumen.static`: existing browser WebRTC viewer. In Electron, it is embedded only for the active session; the React application provides the surrounding desktop experience.
- `lumen.relay`: rendezvous/signalling service. It authenticates pairing and forwards WebRTC offer/answer messages.
- `lumen.ice`: STUN/TURN configuration and short-lived coturn REST credentials or provider-issued managed TURN credentials.

Current media path: Python capture and aiortc WebRTC, with FFmpeg used for available hardware H.264 encoders. WebRTC handles ICE candidate negotiation, UDP connectivity checks and DTLS-SRTP media protection. TURN forwards encrypted packets if a direct candidate pair cannot be established.

## Planned native streaming engine

A future `lumen-native` C++ library should own the latency-sensitive media and input path behind a stable C ABI or N-API boundary:

1. Platform screen capture backends (Windows Graphics Capture/Desktop Duplication, PipeWire on Linux, ScreenCaptureKit on macOS).
2. Hardware H.264/AV1 encoder integration with low-latency presets and explicit frame pacing.
3. System audio capture and playback synchronization using the platform audio APIs.
4. WebRTC native PeerConnection/ICE/DTLS-SRTP integration so direct UDP and TURN fallback preserve existing connectivity semantics.
5. A bounded, timestamped input pipeline with explicit host-side permission checks.
6. Metrics and diagnostics exposed to the React UI without routing video frames through JavaScript.

This native engine is **not implemented in 0.4.0**. It should replace the current Python/aiortc media path incrementally and be validated on each OS before the Python engine is retired. Avoid inventing a custom UDP or QUIC transport until the WebRTC implementation has measured limitations and a concrete interoperability/security design.

## Connection paths

1. LAN: the client connects to the host's local URL and negotiates WebRTC directly. No cloud account, signalling service or relay is required.
2. Direct internet: host and viewer connect outbound to the rendezvous service. ICE attempts a peer-to-peer route first; short-lived TURN credentials are available as fallback.
3. Forced relay: setting `FORCE_MEDIA_RELAY=1` pins the viewer to relay candidates when valid TURN credentials are configured, so TURN forwards encrypted WebRTC media packets.
4. IPv6: ICE can gather IPv6 candidates when the OS interface, NAT and firewall permit it.

## Trust boundaries

- Host access codes are high-entropy temporary secrets and are stored as keyed digests by the rendezvous service.
- Remote input is disabled unless explicitly enabled on the host and confirmed in the client.
- The rendezvous service should be exposed through HTTPS/WSS. TURN media ports must be reachable on the relay host. TURN shared-secret material must never be committed to source control.
- The standalone relay executable is not itself a TURN server; run coturn alongside it for relayed media.
- Public relay deployments need rate limits, abuse controls, monitoring and operational policies beyond this prototype.
