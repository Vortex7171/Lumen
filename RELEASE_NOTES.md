# Lumen 0.3.0

## Added

- Home overview, refreshed navigation, saved-device summary and persisted host preferences.
- Original Lumen SVG/PNG/ICO brand assets and Linux desktop launcher installer.
- WebRTC diagnostics for FPS, bitrate, RTT, jitter, packet loss, decode time, resolution and selected route.
- IPv4/IPv6 interface discovery and address display for local hosting.
- Direct-first ICE configuration using STUN discovery and WebRTC UDP connectivity checks, with coturn TURN fallback.
- Configurable TURN URLs and provider-issued credentials, while keeping the recommended configuration self-hosted on the operator's VPS.
- Relay health reporting for online hosts, active sessions, TURN readiness, STUN server count and media policy.
- Bounded cleanup for the failed-pairing rate-limit table.
- A single automatic reconnect attempt when a WebRTC session enters the failed state.
- One-command VPS bootstrap that generates strong secrets and deploys Lumen signalling, Caddy HTTPS and coturn.

## Changed

- The VPS deployment uses coturn on the host network, avoiding Docker bridge address translation for media relay and allowing the host's IPv4/IPv6 interfaces to be used.
- Media connectivity is direct-first by default. TURN only carries media when ICE cannot establish a direct path, unless the operator explicitly selects TURN-only mode.
- Removed references to a public free TURN relay from the recommended deployment instructions. Public STUN remains configured only for mapped-address discovery.

## Limitations

This release remains an early cross-platform release. It does not yet include adaptive bitrate/resolution control, microphone passthrough, virtual displays, multiple concurrent viewers, AV1/HDR, automatic LAN discovery/UPnP or a custom QUIC transport. Host capture, hardware encoding and input availability still depend on local OS, driver and permission support. Real-world streaming should be tested across the networks and devices that will be used.
