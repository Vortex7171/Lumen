# Lumen VPS deployment

This deployment runs the Lumen WebSocket rendezvous/signalling service, Caddy HTTPS and coturn on **your own Linux VPS**. It does not depend on a third-party free TURN relay or shared public relay credentials.

## Requirements

- A Linux VPS with a public IPv4 address. Public IPv6 is recommended where available.
- Docker Engine and the Docker Compose plugin.
- A DNS hostname whose A record points at the VPS. Add an AAAA record only when the VPS has working IPv6.
- Firewall access to TCP 80/443, TCP+UDP 3478, and UDP 49160–49660. Keep your SSH port open.

## Install

From the repository root:

```bash
cd deploy
sudo ./bootstrap-vps.sh
```

The script asks for the public hostname, generates independent 256-bit secrets for TURN and pairing-code hashing, writes a mode-600 `.env`, validates the Compose configuration and starts the stack. It refuses to overwrite an existing `.env`.

Caddy automatically obtains HTTPS for `DOMAIN`. The same hostname is used by default for TURN DNS. Coturn uses host networking so it binds directly to the VPS interfaces and does not need Docker port forwarding.

## Host computer setup

On every Lumen host computer, set its relay URL to:

```text
https://your-relay-hostname
```

In the desktop app, enable hosting and enter that URL in the relay/rendezvous setting. Connect from another device using the Host ID and pairing code shown by the host.

## Direct-first networking

- Signalling and pairing always use this VPS.
- STUN is used only to discover public mapped addresses.
- WebRTC ICE gathers candidates and performs connectivity checks. The UDP checks are the actual hole-punching attempts.
- When a direct candidate pair succeeds, media flows directly between endpoints.
- When firewalls or NAT behavior prevent a direct route, TURN relays the encrypted WebRTC media through coturn on this VPS.

`FORCE_MEDIA_RELAY=0` is the default. Set it to `1` only when you specifically want all internet media to transit the VPS. TURN-relayed video uses the VPS network capacity and transfer allowance; direct sessions do not send their media through the VPS.

A VPS plan advertised as unlimited traffic can still have fair-use, speed, CPU or concurrent-connection limits. Check the provider's terms and test the actual upload/download throughput.

## Useful commands

```bash
docker compose ps
docker compose logs -f relay turn caddy
docker compose restart relay turn caddy
docker compose pull
docker compose up -d --build
curl https://your-relay-hostname/api/health
```

The health response reports online host count, active sessions, TURN credential readiness and the media policy. It never returns TURN secrets.

## IPv6 and NAT notes

Coturn uses host networking, which avoids the IPv4-only Docker bridge address mapping used by the previous deployment. Public IPv6 still requires a working VPS IPv6 address, an AAAA record, and inbound firewall rules for the TURN ports. Host/client ICE support also depends on each endpoint's OS and network.

For a provider that performs external NAT in front of the VPS, set `TURN_EXTERNAL_IP` in `.env` to the public address mapping expected by coturn, then apply:

```bash
docker compose up -d
```

Do not expose the relay's internal port 8787 directly to the internet. Caddy terminates HTTPS and proxies WebSockets to the relay service.
