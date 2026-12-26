# Lumen architecture

- `lumen.host`: desktop host, local web UI, local WebSocket signalling and WebRTC peer lifecycle.
- `lumen.capture`: lazy-loaded MSS desktop capture and aiortc video track.
- `lumen.relay`: rendezvous/signalling service. It authenticates a temporary access code and forwards WebRTC offer/answer messages; it does not carry normal media packets.
- `lumen.ice`: STUN/TURN configuration and short-lived coturn REST credentials.
- `lumen.static`: browser/PWA client shared by the host and relay pages.

## Connection paths

1. Local: the viewer opens the host's LAN URL and negotiates a WebRTC peer connection directly. No cloud account, signalling service or relay is required.
2. Internet direct: host and viewer connect outbound to a rendezvous service. The service brokers SDP/candidate messages; media is sent directly when ICE finds a usable path.
3. TURN fallback: when direct ICE connectivity fails, short-lived TURN credentials let WebRTC relay encrypted media through coturn.

## Trust boundaries

- Host access codes are high-entropy temporary secrets and are stored as keyed digests by the rendezvous service.
- Remote input is disabled unless explicitly enabled on the host and confirmed in the client.
- The relay should be exposed through HTTPS/WSS. TURN shared-secret material must never be committed to source control.
- Public relay deployments need rate limits, abuse controls, monitoring and operational policies beyond this prototype.
