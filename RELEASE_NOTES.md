# Lumen 0.4.0

## Added

- Rebuilt the desktop application shell using Electron, React and TypeScript.
- Added a dedicated overview, saved computer library, device search, add/remove flows, connection screen, host management and settings views.
- Added a secure preload/IPC boundary so the React renderer does not have direct Node.js access or receive the local backend authentication secret.
- Added a local Python control backend for saved computers, persistent host preferences, media capability checks, host start/stop and trusted-device revocation.
- Added a private, random per-launch token between Electron and the local control API. The API binds to loopback and rejects unauthenticated requests.
- Integrated the existing WebRTC viewer into the Electron session window, with an explicit handshake for direct LAN and relay connections.
- Added Electron packaging workflow for Windows x64, Linux x64 and Apple Silicon macOS, bundling a PyInstaller backend sidecar.
- Added tests for the local bridge authentication, device-library operations and settings validation.

## Kept

- Existing WebRTC pairing and trust tokens, direct-first ICE, TURN fallback, video/audio capture, FFmpeg hardware encoder selection, remote-input opt-in, and session telemetry.
- Existing self-hosted signalling and coturn VPS deployment.

## Architecture note

The desktop UI and local control plane have been separated from the media session. The current streaming path is still Python/aiortc + FFmpeg + WebRTC. A native C++ capture, encode, audio and WebRTC transport engine is a follow-up project; it is not claimed as implemented in this release.

## Limitations

This is still an early remote-desktop implementation. It supports one viewer per host. Adaptive bitrate, microphone streaming, virtual displays, multiple simultaneous viewers, AV1/HDR and a custom transport are not included. Hardware encoding and system audio still require testing on physical devices and OS-specific drivers.
