# Lumen architecture

- `lumen.host`: desktop host, local web UI, local WebSocket signalling and WebRTC peer lifecycle.
- `lumen.capture`: MSS screen capture, FFmpeg-backed hardware H.264 tracks, aiortc software fallback and SoundCard system-output audio.
- `lumen.relay`: rendezvous/signalling service. It authenticates a temporary access code and forwards WebRTC offer/answer messages.
- `lumen.ice`: STUN/TURN configuration, short-lived coturn REST credentials, or provider-issued managed TURN credentials. STUN defaults include Cloudflare and Google endpoints. When TURN is configured, internet clients can be pinned to relay candidates so the TURN service on the relay deployment forwards media packets.
- `lumen.static`: browser/PWA client shared by the host and relay pages.

## Connection paths

1. Local: the viewer opens the host's LAN URL and negotiates a WebRTC peer connection directly. No cloud account, signalling service or relay is required.
2. Direct internet: host and viewer connect outbound to the rendezvous service. ICE gathers direct candidates and attempts a peer-to-peer route first; short-lived TURN credentials are available as a fallback when direct connectivity cannot be established.
3. Forced relay: setting `FORCE_MEDIA_RELAY=1` pins the viewer to relay candidates when valid TURN credentials are configured, so TURN forwards encrypted media packets. WebRTC DTLS-SRTP remains in place.\n4. IPv6: aiortc/browser ICE can gather IPv6 host and server-reflexive candidates when the OS interface and network permit it. The local HTTP host can be bound to `::`; the OS determines whether that socket also accepts IPv4-mapped connections.

## Trust boundaries

- Host access codes are high-entropy temporary secrets and are stored as keyed digests by the rendezvous service.
- Remote input is disabled unless explicitly enabled on the host and confirmed in the client.
- The rendezvous service should be exposed through HTTPS/WSS. TURN media ports must be reachable on the relay host. TURN shared-secret material must never be committed to source control.
- The standalone relay executable is not itself a TURN server; run coturn alongside it for relayed media. WebRTC DTLS-SRTP remains end-to-end encrypted through TURN.
- Public relay deployments need rate limits, abuse controls, monitoring and operational policies beyond this prototype.
