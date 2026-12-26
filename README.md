# Lumen

**Local-first remote desktop streaming.** A cross-platform host/client project with direct LAN sessions, WebRTC internet connectivity, a rendezvous service, and an optional self-hosted relay/TURN deployment.

The initial repository import is being staged by GitHub Actions. The bootstrap workflow imports the complete source tree, runs the automated test suite, builds Windows and Linux host executables, builds and smoke-tests the self-hosted relay container, and publishes a downloadable `v0.1.0` release.

- Windows and Linux standalone host builds
- Browser client served by the host
- Direct local-network sessions without a public account service
- Internet connection setup through a configurable rendezvous server
- Self-hosted relay and coturn deployment files

**Project status:** engineering preview. Audio capture, hardware-accelerated encoding, automatic LAN discovery, UPnP, and a native desktop UI are not yet implemented. A public relay is not deployed by this source release; users can run their own rendezvous and TURN services.

See [README after source import](https://github.com/Vortex7171/Lumen) for setup and limitations.
