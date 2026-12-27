# Lumen 0.4.0

## Added

- Rebuilt the complete desktop workspace with Electron, React and TypeScript.
- New premium dark desktop interface with overview, saved computer library, search, add/remove flows, host controls and preferences.
- Secure Electron preload bridge with context isolation and no renderer Node.js access.
- Private Python desktop service on loopback, authenticated with a per-launch random token.
- Saved-device management, host lifecycle, pairing-code/Host ID display, trusted-device revocation and media capability checks exposed to the desktop UI.
- Dedicated isolated remote-session windows with a streamlined connection and streaming interface.
- Cross-platform Electron package workflow for Windows, Linux and macOS.

## Changed

- The former PySide6/Qt WebEngine application is replaced as the main desktop UI.
- Pairing, configuration, device management and host lifecycle remain in Python.
- The existing WebRTC viewer and aiortc capture/encode path remain the streaming implementation for compatibility while the native engine is developed separately.

## Streaming-engine status

This release does not claim that a C++ media engine is complete. A native C++ engine boundary and readiness plan are documented in `native/README.md`. The next milestone is to replace capture/encoding/transport behind a versioned IPC contract only after LAN, direct internet and TURN end-to-end tests pass.

## Notes

- Install the packaged app normally. Developers can run the Python control plane and Electron renderer from source; see README.md.
- Remote keyboard and mouse input remains disabled by default and must be explicitly enabled by the host.
