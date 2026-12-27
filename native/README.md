# Native streaming engine roadmap

The first Electron release keeps the existing Python/aiortc host and browser WebRTC viewer. This directory is reserved for the next streaming-engine milestone; it does not contain a fake native implementation and is not linked into the 0.3.1 binary.

## Proposed native boundary

The native engine should own:

- OS screen capture adapters (Windows Graphics Capture / DXGI, PipeWire on Linux, ScreenCaptureKit on macOS).
- Hardware H.264 and AV1 encoding with FFmpeg and platform encoders.
- System audio capture and low-latency audio transport.
- ICE connectivity, DTLS-SRTP, RTP media and TURN fallback through a maintained WebRTC-compatible transport (evaluate libdatachannel).
- Relative pointer, keyboard, clipboard and gamepad input with explicit host-side permissions.

Electron should communicate with the engine through a narrow, versioned local IPC protocol. Keep device management, pairing policy and relay configuration in the Python control plane until the native transport can implement the existing security semantics.

## Readiness gates

Do not switch the default engine until capture/encode/transport integration tests pass, media remains encrypted, remote input is opt-in, and complete sessions work on supported Windows and Linux hardware through LAN, direct internet and TURN fallback. The Python/aiortc implementation remains the compatibility fallback during migration.
