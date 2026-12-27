# Lumen architecture

## Desktop application (0.3.1)

- `desktop/`: Electron main process, isolated preload bridge and React + TypeScript renderer. This is the complete desktop workspace UI.
- `lumen.desktop_service`: private loopback-only control-plane service launched by Electron. It owns the saved-computer library, settings, host lifecycle, media diagnostics and trusted-device administration.
- `lumen.host`: host-side FastAPI service, local WebSocket signalling and WebRTC peer lifecycle.
- `lumen.capture`: screen capture, FFmpeg-backed hardware H.264 tracks, aiortc software fallback and SoundCard system-output audio.
- `lumen.relay`: rendezvous/signalling service. It authenticates a temporary pairing code and forwards WebRTC offer/answer messages.
- `lumen.static`: compact connection and streaming view, shared by local hosts and the relay. The Electron desktop opens it in a separate isolated session window.

## Process boundaries

1. Electron owns the visible desktop application and presentation state.
2. A random per-launch secret authenticates Electron-to-Python requests over loopback HTTP. The secret is passed through the child process environment and is never persisted.
3. The Python service owns configuration, saved devices, pairing/host lifecycle and media capability reporting.
4. The stream session uses the existing WebRTC viewer and aiortc host implementation. Remote input remains disabled by default and requires host opt-in.

## Streaming transport today

- Local: the viewer opens the host's LAN URL and negotiates a WebRTC peer connection directly.
- Direct internet: host and viewer connect outbound to the rendezvous service. ICE gathers direct candidates and attempts peer-to-peer connectivity first.
- Relay fallback: short-lived TURN credentials are issued by the configured relay. TURN forwards encrypted WebRTC media packets when direct connectivity cannot be established.
- The signalling relay does not receive or forward media in the normal direct path.
- WebRTC media uses DTLS-SRTP. The VPS should be exposed through HTTPS/WSS, with TURN media ports open when fallback relay is required.

## Native media-engine direction

The 0.3.1 desktop rewrite does **not** claim a production C++ streaming engine. Replacing the working aiortc/WebRTC media path in the same release as a complete UI migration would make it too easy to ship a pretty shell with broken streaming.

The next native-engine milestone should isolate platform capture, audio capture, H.264/AV1 encoding, ICE/DTLS-SRTP/RTP transport and OS input behind a versioned IPC interface. A C++ implementation should be built around FFmpeg plus a maintained WebRTC-compatible transport such as libdatachannel, with per-platform capture adapters. The React UI should only consume session state and media surfaces; it should not know which engine implementation is active.

The native engine is not considered ready until there are automated codec/transport tests and real end-to-end sessions across LAN, direct internet and TURN fallback on Windows and Linux. The existing Python streaming path remains the fallback until those gates pass.
