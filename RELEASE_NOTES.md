# Lumen 0.1.1 — executable launch fix

This patch release fixes a command-line argument issue in the bundled Windows and Linux host executables.

## Fixed

- The bundled executable now starts the host automatically when launched with no subcommand.
- The executable also accepts an optional explicit `host` subcommand without duplicating it.
- Host flags such as `--port`, `--relay` and `--allow-input` continue to work.

## Included from 0.1.0

- Browser/PWA client and direct WebRTC LAN streaming.
- Internet rendezvous signalling and optional coturn TURN credentials.
- Self-hosted relay Docker Compose source bundle and prebuilt Linux AMD64 container image.
- Encrypted WebRTC media transport and view-only-by-default remote input controls.

This remains an engineering preview. Audio, hardware video encoding, automatic LAN discovery, UPnP and native GUI clients are not included yet.
