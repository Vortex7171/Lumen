# Lumen 0.3.2

## Fixed

- Stop bundling the Linux build machine's glibc system libraries in the PyInstaller sidecar. Linux builds now use an Ubuntu 22.04 baseline, and CI checks that `libmvec.so.1` is not embedded in the service archive.
- Use the same Lumen connection-mark SVG in the desktop sidebar, the Windows `.ico`, the Linux PNG and the macOS `.icns` app icons.
- Replace the decorative overview illustration and placeholder connection claims with a simpler device-first overview and accurate relay configuration status.
- Keep the UI audio default consistent with the backend and show a clear startup error when the local service cannot launch.

## Fixed

- Generate a multi-resolution Windows icon from the 512×512 app artwork, correcting the Windows package failure.
- Validate device and relay URLs more strictly and report corrupted device-library data clearly.
- Keep system-audio capture disabled by default consistently across first launch and API validation.
- Pin Electron build-tool versions so later dependency updates cannot silently change this release build.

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
