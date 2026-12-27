# Unreleased — Lumen desktop polish and diagnostics

## Added

- A Home overview with saved-device count, host status, last-opened device, and direct navigation to adding devices, the device library, and host setup.
- Persistent settings updates for host port, relay URL, remote input permission, audio capture and encoder preference.
- An original Lumen SVG brand mark, desktop window icon, web favicon, PWA icons, PNG sizes from 16×16 through 512×512, and a Windows ICO for packaged builds.
- A Linux desktop entry and per-user installer script.
- Expanded WebRTC diagnostics showing FPS, received bitrate, RTT, jitter, packet loss, average decode time, resolution, route and connection state.
- Tests for the direct-first ICE default and explicit TURN-only setting.

## Changed

- Internet ICE now prefers direct peer-to-peer connectivity by default and uses TURN as a fallback. Set `FORCE_MEDIA_RELAY=1` to force TURN.

## Scope

This is an incremental product-polish update, not the full roadmap. Existing WebRTC, pairing, trust-store, host capture and encoder components remain in place. No public relay is operated by the project, and this update does not claim adaptive bitrate, multiple viewers, virtual displays, microphone streaming, AV1/HDR, or complete native Windows capture support.
