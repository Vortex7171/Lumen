import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity, ArrowRight, AudioLines, Check, CheckCircle2, ChevronRight, CircleHelp,
  Copy, Cpu, Eye, EyeOff, Globe2, Home, Keyboard, Laptop, LoaderCircle, Monitor,
  MonitorCog, MoreHorizontal, Network, Plus, Power, RadioTower, RefreshCw, Search,
  Settings2, ShieldCheck, Trash2, Volume2, X
} from "lucide-react";

type Device = { device_id: string; name: string; address: string; host_id: string };
type Settings = {
  port: number; relay_url: string; allow_input: boolean; capture_audio: boolean;
  video_encoder: string;
};
type HostInfo = {
  running: boolean; name?: string; host_id?: string; access_code?: string; port?: number;
  relay_url?: string; urls?: string[]; allow_input?: boolean; capture_audio?: boolean;
  video_encoder?: string; trusted_devices?: Array<{ device_id: string; name: string }>;
};
type Status = { version: string; host_running: boolean; host: HostInfo; addresses: string[] };
type View = "home" | "devices" | "host" | "settings";
const defaults: Settings = {
  port: 47821, relay_url: "", allow_input: false, capture_audio: false, video_encoder: "auto"
};

async function api<T>(path: string, method: "GET" | "POST" | "PUT" | "DELETE" = "GET", body?: unknown) {
  return window.lumen.request<T>({ path, method, body });
}
function originOf(address: string): string { return new URL(address).origin; }
function embeddedUrl(device: Device): string {
  const url = new URL(device.address);
  url.searchParams.set("embed", "1");
  if (device.host_id) url.searchParams.set("host_id", device.host_id);
  return url.toString();
}

export default function App() {
  const [view, setView] = useState<View>("home");
  const [devices, setDevices] = useState<Device[]>([]);
  const [settings, setSettings] = useState<Settings>(defaults);
  const [host, setHost] = useState<HostInfo>({ running: false });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [deviceName, setDeviceName] = useState("");
  const [deviceAddress, setDeviceAddress] = useState("");
  const [hostId, setHostId] = useState("");
  const [notice, setNotice] = useState("");
  const [sessionDevice, setSessionDevice] = useState<Device | null>(null);
  const [pairingCode, setPairingCode] = useState("");
  const [frameUrl, setFrameUrl] = useState("");
  const [sessionStarted, setSessionStarted] = useState(false);
  const [media, setMedia] = useState<Record<string, unknown> | null>(null);
  const [showCode, setShowCode] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const refresh = useCallback(async () => {
    const [deviceData, settingsData, statusData] = await Promise.all([
      api<{ devices: Device[] }>("/api/v1/devices"),
      api<Settings>("/api/v1/settings"),
      api<Status>("/api/v1/status")
    ]);
    setDevices(deviceData.devices || []);
    setSettings({ ...defaults, ...settingsData });
    setHost(statusData.host || { running: false });
  }, []);

  useEffect(() => {
    refresh()
      .catch((error) => setNotice(error instanceof Error ? error.message : "Could not load Lumen."))
      .finally(() => setLoading(false));
  }, [refresh]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const data = event.data as { type?: string; message?: string } | null;
      if (!data || !sessionDevice) return;
      let trustedOrigin = "";
      try { trustedOrigin = originOf(sessionDevice.address); } catch { return; }
      if (event.origin !== trustedOrigin || event.source !== iframeRef.current?.contentWindow) return;
      if (data.type === "lumen-ready") {
        iframeRef.current?.contentWindow?.postMessage({
          type: "lumen-connect",
          direct: !sessionDevice.host_id,
          hostId: sessionDevice.host_id,
          accessCode: pairingCode.trim().toUpperCase()
        }, trustedOrigin);
      } else if (data.type === "lumen-disconnected") {
        setSessionDevice(null);
        setFrameUrl("");
        setSessionStarted(false);
        setPairingCode("");
      } else if (data.type === "lumen-error") {
        setNotice(data.message || "The remote session encountered an error.");
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [sessionDevice, pairingCode]);

  const filteredDevices = useMemo(() => devices.filter((device) => {
    const value = (device.name + " " + device.address + " " + device.host_id).toLowerCase();
    return value.includes(search.toLowerCase());
  }), [devices, search]);

  async function addDevice(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api("/api/v1/devices", "POST", {
        name: deviceName, address: deviceAddress, host_id: hostId
      });
      await refresh();
      setModalOpen(false);
      setDeviceName("");
      setDeviceAddress("");
      setHostId("");
      setNotice("Computer added to your library.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not add that computer.");
    } finally { setBusy(false); }
  }

  async function removeDevice(device: Device) {
    try {
      await api("/api/v1/devices/" + encodeURIComponent(device.device_id), "DELETE");
      await refresh();
      setNotice(device.name + " was removed.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not remove that computer.");
    }
  }

  async function saveSettings(event?: FormEvent) {
    event?.preventDefault();
    setBusy(true);
    try {
      const saved = await api<Settings>("/api/v1/settings", "PUT", settings);
      setSettings({ ...defaults, ...saved });
      setNotice("Preferences saved.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not save preferences.");
    } finally { setBusy(false); }
  }

  async function toggleHost() {
    setBusy(true);
    try {
      if (host.running) {
        await api("/api/v1/host/stop", "POST");
        setHost({ running: false });
        setNotice("Hosting stopped.");
      } else {
        const result = await api<{ host: HostInfo }>("/api/v1/host/start", "POST", settings);
        setHost(result.host);
        setNotice("This computer is now ready to host.");
      }
      await refresh();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not change host status.");
    } finally { setBusy(false); }
  }

  async function checkMedia() {
    setBusy(true);
    try {
      setMedia(await api<Record<string, unknown>>("/api/v1/media-capabilities"));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Media check failed.");
    } finally { setBusy(false); }
  }

  function connect(device: Device) {
    setSessionDevice(device);
    setFrameUrl("");
    setPairingCode("");
    setSessionStarted(false);
    setNotice("");
  }

  function startSession(event: FormEvent) {
    event.preventDefault();
    if (!sessionDevice) return;
    try {
      setFrameUrl(embeddedUrl(sessionDevice));
      setSessionStarted(true);
    } catch { setNotice("That computer address is not valid."); }
  }

  async function copy(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(label + " copied.");
    } catch { setNotice("Could not copy " + label.toLowerCase() + "."); }
  }

  async function revoke(deviceId: string) {
    try {
      const result = await api<{ devices: HostInfo["trusted_devices"] }>(
        "/api/v1/host/trusted/" + encodeURIComponent(deviceId), "DELETE"
      );
      setHost((current) => ({ ...current, trusted_devices: result.devices || [] }));
      setNotice("Paired device access revoked.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not revoke that device.");
    }
  }

  function changeSetting<K extends keyof Settings>(key: K, value: Settings[K]) {
    setSettings((current) => ({ ...current, [key]: value }));
  }

  const nav = [
    { id: "home" as const, label: "Overview", icon: Home },
    { id: "devices" as const, label: "Computers", icon: Monitor },
    { id: "host" as const, label: "Host this PC", icon: RadioTower },
    { id: "settings" as const, label: "Settings", icon: Settings2 }
  ];

  if (sessionDevice) {
    return (
      <div className="session-shell">
        <header className="session-header">
          <button className="back-button" onClick={() => {
            setSessionDevice(null); setFrameUrl(""); setSessionStarted(false);
          }}><X size={17} /> Exit session</button>
          <div className="session-heading">
            <div className="session-heading-icon"><Monitor size={17} /></div>
            <div><strong>{sessionDevice.name}</strong><span>{sessionDevice.address}</span></div>
          </div>
          <div className="session-secure"><ShieldCheck size={15} /> Encrypted connection</div>
        </header>
        {sessionStarted ? (
          <iframe ref={iframeRef} className="remote-frame" title={"Lumen session with " + sessionDevice.name}
            src={frameUrl} allow="autoplay; fullscreen; clipboard-read; clipboard-write"
            />
        ) : (
          <div className="session-gate">
            <div className="session-gate-card">
              <div className="session-gate-icon"><ShieldCheck size={25} /></div>
              <div className="eyebrow">SECURE SESSION</div>
              <h1>Connect to {sessionDevice.name}</h1>
              <p>Lumen will establish a direct connection where possible, using your configured encrypted relay when needed.</p>
              <form onSubmit={startSession}>
                <label htmlFor="pairing-code">PAIRING CODE <span>· FIRST CONNECTION ONLY</span></label>
                <div className="secret-input">
                  <input id="pairing-code" type={showCode ? "text" : "password"} value={pairingCode}
                    onChange={(event) => setPairingCode(event.target.value.toUpperCase().slice(0, 14))}
                    placeholder="ABCD-EFGH-JKLM" autoComplete="off" />
                  <button type="button" aria-label="Toggle pairing code visibility" onClick={() => setShowCode(!showCode)}>
                    {showCode ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                <div className="security-note"><ShieldCheck size={15} /> Once paired, this device is remembered by the host.</div>
                <button className="button button-primary button-wide" type="submit">Start secure session <ArrowRight size={16} /></button>
              </form>
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-icon"><span className="brand-glyph">L</span></div>
          <div><strong>Lumen</strong><span>REMOTE DESKTOP</span></div>
          <span className="brand-version">0.4</span>
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="main-nav">
          {nav.map((item) => {
            const Icon = item.icon;
            return <button key={item.id} className={"nav-item " + (view === item.id ? "active" : "")}
              onClick={() => setView(item.id)}>
              <Icon size={17} strokeWidth={1.8} /><span>{item.label}</span>
              {item.id === "devices" && <span className="nav-count">{devices.length}</span>}
            </button>;
          })}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-status">
          <div className={"status-orb " + (host.running ? "is-live" : "")} />
          <div><strong>{host.running ? "This PC is online" : "Ready when you are"}</strong>
            <span>{host.running ? "Hosting enabled" : "Local-first by design"}</span></div>
        </div>
        <div className="sidebar-footer"><ShieldCheck size={14} /> PRIVATE BY DEFAULT</div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><ChevronRight size={14} />
            <strong>{nav.find((item) => item.id === view)?.label || "Overview"}</strong></div>
          <div className="topbar-actions">
            <div className="connection-pill"><span className="pulse-dot" /> {host.running ? "Host active" : "Desktop ready"}</div>
            <button className="icon-action" title="Refresh status" onClick={() => refresh().catch((error) => setNotice(String(error)))}>
              <RefreshCw size={16} /></button>
            <div className="profile-chip"><div className="profile-avatar">L</div><span>Local device</span></div>
          </div>
        </header>

        <div className="page-content">
          {loading && <div className="loading-screen"><LoaderCircle className="spin" size={23} /> Loading Lumen…</div>}
          {!loading && view === "home" && (
            <>
              <section className="hero-panel">
                <div className="hero-content">
                  <div className="eyebrow"><span className="eyebrow-mark" /> YOUR WORKSPACE, CONNECTED</div>
                  <h1>Your computers.<br /><span>One smooth connection.</span></h1>
                  <p>Reach your desktop from anywhere. Fast direct connections on your network, with encrypted relay fallback when you’re away.</p>
                  <div className="hero-actions">
                    <button className="button button-primary" onClick={() => setModalOpen(true)}><Plus size={17} /> Add a computer</button>
                    <button className="button button-quiet" onClick={() => setView("host")}><RadioTower size={16} /> Host this PC</button>
                  </div>
                  <div className="hero-foot"><ShieldCheck size={14} /> No account required <span /> End-to-end encrypted media</div>
                </div>
                <div className="hero-art" aria-hidden="true">
                  <div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="art-glow" />
                  <div className="art-monitor">
                    <div className="art-window-top"><i /><i /><i /><span>lumen://session</span></div>
                    <div className="art-screen"><div className="art-screen-sidebar"><b /><i /><i /><i /></div>
                      <div className="art-screen-main"><div /><div /><div /></div></div>
                    <div className="art-monitor-neck" /><div className="art-monitor-base" />
                  </div>
                  <div className="art-chip chip-top"><span className="chip-dot" /> DIRECT CONNECTION</div>
                  <div className="art-chip chip-bottom"><ShieldCheck size={15} /> SECURE STREAM</div>
                </div>
              </section>

              <section className="metric-grid">
                <Metric icon={<Monitor size={17} />} tone="blue" label="YOUR COMPUTERS" value={String(devices.length).padStart(2, "0")} detail="Saved in your library" />
                <Metric icon={<RadioTower size={17} />} tone="green" label="THIS COMPUTER" value={host.running ? "Online" : "Offline"} detail={host.running ? "Ready to accept a session" : "Hosting is turned off"} />
                <Metric icon={<Network size={17} />} tone="violet" label="CONNECTION MODE" value="Direct first" detail="Relay fallback when needed" />
                <Metric icon={<ShieldCheck size={17} />} tone="amber" label="PRIVACY" value="Encrypted" detail="WebRTC media protection" />
              </section>

              <section className="section-block">
                <div className="section-heading"><div><div className="eyebrow">YOUR LIBRARY</div><h2>Recent computers</h2></div>
                  <button className="text-link" onClick={() => setView("devices")}>View all <ArrowRight size={15} /></button></div>
                {devices.length === 0 ? (
                  <div className="empty-state"><div className="empty-icon"><Laptop size={24} /></div>
                    <h3>Your device library is ready</h3>
                    <p>Add a computer using its LAN address or your Lumen relay address. Pair once and it stays saved here.</p>
                    <button className="button button-primary" onClick={() => setModalOpen(true)}><Plus size={16} /> Add your first computer</button>
                  </div>
                ) : <div className="device-grid">{devices.slice(0, 4).map((device) =>
                  <DeviceCard key={device.device_id} device={device} onConnect={connect} onRemove={removeDevice} />)}</div>}
              </section>
            </>
          )}

          {!loading && view === "devices" && (
            <section className="page-section">
              <div className="page-heading-row"><div><div className="eyebrow">DEVICE LIBRARY</div><h1>Your computers</h1><p>Saved desktops and workstations, ready to connect.</p></div>
                <button className="button button-primary" onClick={() => setModalOpen(true)}><Plus size={16} /> Add computer</button></div>
              <div className="library-toolbar"><div className="search-box"><Search size={16} />
                <input placeholder="Search computers…" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
                <span>{filteredDevices.length} {filteredDevices.length === 1 ? "computer" : "computers"}</span></div>
              {filteredDevices.length ? <div className="device-list">{filteredDevices.map((device) =>
                <DeviceCard key={device.device_id} device={device} onConnect={connect} onRemove={removeDevice} />)}</div> :
                <div className="empty-state"><div className="empty-icon"><Monitor size={24} /></div>
                  <h3>{search ? "No matching computers" : "Nothing here yet"}</h3>
                  <p>{search ? "Try another name or address." : "Add a computer to start your Lumen library."}</p>
                  {!search && <button className="button button-primary" onClick={() => setModalOpen(true)}><Plus size={16} /> Add computer</button>}
                </div>}
            </section>
          )}

          {!loading && view === "host" && (
            <section className="page-section">
              <div className="page-heading-row"><div><div className="eyebrow">SHARE THIS DEVICE</div><h1>Host this PC</h1>
                <p>Let another trusted device securely view and control this computer.</p></div>
                <span className={"state-badge " + (host.running ? "state-live" : "")}><span /> {host.running ? "Hosting active" : "Not hosting"}</span></div>
              <div className="host-layout">
                <div className="panel host-main-panel">
                  <div className="panel-topline"><div className="panel-icon"><RadioTower size={18} /></div>
                    <div><h3>Host status</h3><p>Start or stop the local Lumen host service.</p></div></div>
                  <div className="host-toggle-row"><div><strong>{host.running ? "Your PC is available" : "Your PC is private"}</strong>
                    <span>{host.running ? "Trusted devices can reconnect using their device token." : "Hosting is off. Your computer is not accepting remote sessions."}</span></div>
                    <button className={"button " + (host.running ? "button-danger" : "button-primary")} onClick={toggleHost} disabled={busy}>
                      {busy ? <LoaderCircle size={16} className="spin" /> : <Power size={16} />}{host.running ? "Stop hosting" : "Start hosting"}</button></div>
                  {host.running && <>
                    <div className="host-share-grid">
                      <ShareItem label="HOST ID" value={host.host_id || ""} onCopy={copy} />
                      <ShareItem label="PAIRING CODE" value={host.access_code || ""} onCopy={copy} code />
                    </div>
                    <div className="host-addresses"><span>LOCAL ADDRESSES</span>
                      {(host.urls || []).map((url) => <button key={url} onClick={() => copy(url, "Address")}>{url}<Copy size={13} /></button>)}</div>
                  </>}
                </div>
                <div className="panel">
                  <div className="panel-topline"><div className="panel-icon panel-icon-green"><ShieldCheck size={18} /></div>
                    <div><h3>Trusted devices</h3><p>Devices that have paired with this host.</p></div></div>
                  {host.running && host.trusted_devices?.length ? <div className="trusted-list">
                    {host.trusted_devices.map((device) => <div className="trusted-row" key={device.device_id}>
                      <div className="trusted-avatar"><Monitor size={15} /></div><strong>{device.name}</strong>
                      <button onClick={() => revoke(device.device_id)} title="Revoke access"><Trash2 size={15} /></button></div>)}
                  </div> : <div className="panel-empty"><ShieldCheck size={20} />
                    <span>{host.running ? "No devices paired yet." : "Start hosting to manage paired devices."}</span></div>}
                </div>
              </div>
              <div className="info-banner"><CircleHelp size={17} /><div><strong>How remote access works</strong>
                <span>Signalling and pairing use your configured Lumen relay. Media tries a direct encrypted WebRTC path first; TURN relays media only when a direct path cannot be established.</span></div></div>
            </section>
          )}

          {!loading && view === "settings" && (
            <section className="page-section">
              <div className="page-heading-row"><div><div className="eyebrow">PREFERENCES</div><h1>Settings</h1><p>Tune hosting, connectivity and media behaviour.</p></div>
                <button className="button button-primary" onClick={() => saveSettings()} disabled={busy}>
                  {busy ? <LoaderCircle size={16} className="spin" /> : <Check size={16} />} Save changes</button></div>
              <form className="settings-layout" onSubmit={saveSettings}>
                <div className="panel settings-panel">
                  <div className="panel-topline"><div className="panel-icon"><Network size={18} /></div>
                    <div><h3>Connectivity</h3><p>Set up your local host and internet rendezvous service.</p></div></div>
                  <div className="field-grid">
                    <label className="field"><span>HOST PORT</span><input type="number" min="1024" max="65535" value={settings.port}
                      onChange={(event) => changeSetting("port", Number(event.target.value))} /></label>
                    <label className="field field-wide"><span>YOUR LUMEN RELAY URL</span><input value={settings.relay_url}
                      onChange={(event) => changeSetting("relay_url", event.target.value)} placeholder="https://relay.example.com" /></label>
                  </div>
                  <div className="setting-hint"><Globe2 size={15} /> Use your own HTTPS relay for internet connections. LAN connections work without one.</div>
                </div>
                <div className="panel settings-panel">
                  <div className="panel-topline"><div className="panel-icon panel-icon-violet"><MonitorCog size={18} /></div>
                    <div><h3>Streaming</h3><p>Choose how this computer captures and encodes a session.</p></div></div>
                  <label className="field"><span>VIDEO ENCODER</span><select value={settings.video_encoder}
                    onChange={(event) => changeSetting("video_encoder", event.target.value)}>
                    <option value="auto">Automatic (recommended)</option><option value="nvenc">NVIDIA NVENC</option>
                    <option value="qsv">Intel Quick Sync</option><option value="amf">AMD AMF</option>
                    <option value="vaapi">VAAPI (Linux)</option><option value="videotoolbox">VideoToolbox (macOS)</option>
                    <option value="software">Software (CPU)</option></select></label>
                  <Toggle label="Stream system audio" detail="Capture sound playing through this computer."
                    checked={settings.capture_audio} onChange={(value) => changeSetting("capture_audio", value)} icon={<Volume2 size={17} />} />
                  <Toggle label="Allow remote input" detail="Let the connected viewer use keyboard and mouse. Off by default."
                    checked={settings.allow_input} onChange={(value) => changeSetting("allow_input", value)} icon={<Keyboard size={17} />} />
                  <div className="media-check-row"><button className="button button-secondary" type="button" onClick={checkMedia} disabled={busy}>
                    <Activity size={15} /> Check media support</button><span>Detect installed FFmpeg encoders and audio output.</span></div>
                  {media && <div className="media-result"><strong>Media capabilities detected</strong>
                    <span>FFmpeg: {String(media.ffmpeg || "Not found")}</span>
                    <span>Hardware encoders: {((media.hardware_encoders as string[]) || []).join(", ") || "None detected"}</span>
                    <span>Audio output: {String(media.audio_output || media.audio_error || "Not detected")}</span></div>}
                </div>
                <div className="setting-footnote"><ShieldCheck size={15} /> Remote input is a powerful feature. Only enable it for people and devices you trust. Changes apply the next time hosting starts.</div>
              </form>
            </section>
          )}
        </div>
      </main>

      {modalOpen && <div className="modal-backdrop" onMouseDown={(event) => {
        if (event.target === event.currentTarget) setModalOpen(false);
      }}>
        <form className="modal-card" onSubmit={addDevice}>
          <button className="modal-close" type="button" onClick={() => setModalOpen(false)}><X size={18} /></button>
          <div className="modal-icon"><Plus size={20} /></div>
          <div className="eyebrow">NEW DEVICE</div><h2>Add a computer</h2>
          <p>Save a computer to your library. Use its LAN address at home or your relay address when connecting over the internet.</p>
          <label className="field"><span>COMPUTER NAME</span><input value={deviceName} onChange={(event) => setDeviceName(event.target.value)}
            placeholder="e.g. Gaming PC" required maxLength={64} autoFocus /></label>
          <label className="field"><span>HOST OR RELAY ADDRESS</span><input value={deviceAddress}
            onChange={(event) => setDeviceAddress(event.target.value)} placeholder="http://192.168.1.20:47821" required /></label>
          <label className="field"><span>HOST ID <small>· REQUIRED FOR RELAY CONNECTIONS</small></span>
            <input value={hostId} onChange={(event) => setHostId(event.target.value.toLowerCase())}
              placeholder="e.g. a1b2c3d4e5f6" maxLength={20} /></label>
          <div className="modal-note"><ShieldCheck size={15} /> Pairing happens the first time you connect. The token is saved by the host-specific browser profile.</div>
          <button className="button button-primary button-wide" type="submit" disabled={busy}>
            {busy ? <LoaderCircle size={16} className="spin" /> : <Plus size={16} />} Save computer</button>
        </form>
      </div>}

      {notice && <div className="toast" role="status"><CheckCircle2 size={16} /> {notice}
        <button onClick={() => setNotice("")}><X size={14} /></button></div>}
    </div>
  );
}

function Metric({ icon, tone, label, value, detail }: {
  icon: ReactNode; tone: string; label: string; value: string; detail: string;
}) {
  return <div className="metric-card"><div className={"metric-icon metric-" + tone}>{icon}</div>
    <span>{label}</span><strong>{value}</strong><small>{detail}</small></div>;
}

function ShareItem({ label, value, onCopy, code = false }: {
  label: string; value: string; onCopy: (value: string, label: string) => void; code?: boolean;
}) {
  return <div className="share-item"><span>{label}</span><strong className={code ? "mono-code" : ""}>{value}</strong>
    <button onClick={() => onCopy(value, label)}><Copy size={14} /> Copy</button></div>;
}

function DeviceCard({ device, onConnect, onRemove }: {
  device: Device; onConnect: (device: Device) => void; onRemove: (device: Device) => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  let hostname = device.address;
  try { hostname = new URL(device.address).hostname; } catch { /* validated by the backend */ }
  return <article className="device-card">
    <div className="device-card-top"><div className="device-art"><Monitor size={23} /><span className="device-art-glow" /></div>
      <button className="more-button" onClick={() => setMenuOpen(!menuOpen)}><MoreHorizontal size={18} /></button>
      {menuOpen && <div className="device-menu"><button onClick={() => { onRemove(device); setMenuOpen(false); }}>
        <Trash2 size={14} /> Remove computer</button></div>}</div>
    <div className="device-card-info"><h3>{device.name}</h3><span><i className="small-dot" /> {hostname}</span></div>
    <div className="device-card-bottom"><span className="device-type"><Laptop size={14} /> {device.host_id ? "Remote host" : "Direct host"}</span>
      <button className="connect-button" onClick={() => onConnect(device)}>Connect <ArrowRight size={14} /></button></div>
  </article>;
}

function Toggle({ label, detail, checked, onChange, icon }: {
  label: string; detail: string; checked: boolean; onChange: (value: boolean) => void; icon: ReactNode;
}) {
  return <div className="toggle-row"><div className="toggle-icon">{icon}</div>
    <div className="toggle-copy"><strong>{label}</strong><span>{detail}</span></div>
    <button type="button" role="switch" aria-checked={checked} className={"switch " + (checked ? "switch-on" : "")}
      onClick={() => onChange(!checked)}><i /></button></div>;
}
