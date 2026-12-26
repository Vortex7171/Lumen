# Lumen architecture

- `lumen.host`: desktop host, local web UI, local WebSocket signalling and WebRTC peer lifecycle.
- `lumen.capture`: MSS screen capture, FFmpeg-backed hardware H.264 tracks, aiortc software fallback and SoundCard system-output audio.
- `lumen.relay`: rendezvous/signalling service. It authenticates a temporary access code and forwards WebRTC offer/answer messages.
- `lumen.ice`: STUN/TURN configuration and short-lived coturn REST credentials. When TURN is configured, internet clients can be pinned to relay candidates so the TURN service on the relay deployment forwards media packets.
- `lumen.static`: browser/PWA client shared by the host and relay pages.

## Connection paths

1. Local: the viewer opens the host's LAN URL and negotiates a WebRTC peer connection directly. No cloud account, signalling service or relay is required.
2. Internet relayed: host and viewer connect outbound to the rendezvous service. The service brokers SDP/candidate messages and supplies short-lived TURN credentials. With forced-relay enabled, the viewer uses relay-only ICE candidates and TURN forwards the encrypted media packets.
3. Direct internet: optional `FORCE_MEDIA_RELAY=0` mode allows ICE to choose a direct peer-to-peer path and uses TURN only when required.

## Trust boundaries

- Host access codes are high-entropy temporary secrets and are stored as keyed digests by the rendezvous service.
- Remote input is disabled unless explicitly enabled on the host and confirmed in the client.
- The rendezvous service should be exposed through HTTPS/WSS. TURN media ports must be reachable on the relay host. TURN shared-secret material must never be committed to source control.
- The standalone relay executable is not itself a TURN server; run coturn alongside it for relayed media. WebRTC DTLS-SRTP remains end-to-end encrypted through TURN.
- Public relay deployments need rate limits, abuse controls, monitoring and operational policies beyond this prototype.
