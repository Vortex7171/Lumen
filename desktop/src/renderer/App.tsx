import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import {
  Activity,
  ArrowRight,
  AudioLines,
  Check,
  ChevronRight,
  CircleHelp,
  Copy,
  Cpu,
  Globe2,
  HardDrive,
  Home,
  Laptop,
  LayoutGrid,
  LockKeyhole,
  Monitor,
  MonitorUp,
  Network,
  Plus,
  Power,
  Radio,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Signal,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Wifi,
  X,
  Zap
} from "lucide-react";

type Page = "home" | "devices" | "host" | "settings";
type Device = {
  device_id: string;
  name: string;
  address: string;
  host_id: string;
};
type Settings = {
  host_port: number;
  relay_url: string;
  allow_input: boolean;
  capture_audio: boolean;
  video_encoder: string;
  max_width: number;
};
type TrustedDevice = {
  device_id: string;
  name: string;
  paired_at: number;
};
type HostStatus = {
  running: boolean;
  host_id: string;
  pairing_code: string;
  urls: string[];
  relay_url?: string;
  trusted_devices: TrustedDevice[];
};
type MediaInfo = {
  ffmpeg?: string;
  hardware_encoders?: string[];
  audio_output?: string;
  audio_error?: string;
};

const defaultSettings: Settings = {
  host_port: 47821,
  relay_url: "",
  allow_input: false,
  capture_audio: true,
  video_encoder: "auto",
  max_width: 1920
};

const api = <T,>(method: "GET" | "POST" | "PUT" | "DELETE", endpoint: string, body?: unknown) =>
  window.lumen.api<T>(method, endpoint, body);

function App() {
  const [page, setPage] = useState<Page>("home");
  const [devices, setDevices] = useState<Device[]>([]);
  const [settings, setSettings] = useState<Settings>(defaultSettings);
  const [host, setHost] = useState<HostStatus>({
    running: false,
    host_id: "",
    pairing_code: "",
    urls: [],
    trusted_devices: []
  });
  const [media, setMedia] = useState<MediaInfo | null>(null);
  const [search, setSearch] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [serviceReady, setServiceReady] = useState(false);

  const notify = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(""), 3200);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [nextDevices, nextSettings, nextHost] = await Promise.all([
        api<Device[]>("GET", "/api/desktop/devices"),
        api<Settings>("GET", "/api/desktop/settings"),
        api<HostStatus>("GET", "/api/desktop/host"),
        api("GET", "/api/desktop/health")
      ]);
      setDevices(nextDevices);
      setSettings(nextSettings);
      setHost(nextHost);
      setServiceReady(true);
    } catch (error) {
      setServiceReady(false);
      notify(error instanceof Error ? error.message : "The Lumen service is unavailable.");
    }
  }, [notify]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const filteredDevices = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return devices;
    return devices.filter((device) =>
      [device.name, device.address, device.host_id].some((value) => value.toLowerCase().includes(term))
    );
  }, [devices, search]);

  const addDevice = async (event: FormEvent<HTMLFormElement>, values: {
    name: string;
    address: string;
    host_id: string;
  }) => {
    event.preventDefault();
    setBusy(true);
    try {
      await api<Device>("POST", "/api/desktop/devices", values);
      setAddOpen(false);
      await refresh();
      notify("Computer added to your library.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not add that computer.");
    } finally {
      setBusy(false);
    }
  };

  const removeDevice = async (device: Device) => {
    setBusy(true);
    try {
      await api("DELETE", "/api/desktop/devices/" + encodeURIComponent(device.device_id));
      await refresh();
      notify(device.name + " removed.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not remove that computer.");
    } finally {
      setBusy(false);
    }
  };

  const connectDevice = async (device: Device) => {
    try {
      await window.lumen.openSession(device);
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not open the remote session.");
    }
  };

  const toggleHost = async () => {
    setBusy(true);
    try {
      const next = await api<HostStatus>(
        "POST",
        host.running ? "/api/desktop/host/stop" : "/api/desktop/host/start"
      );
      setHost(next);
      notify(next.running ? "This computer is now available to connect to." : "Hosting has stopped.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not change host status.");
    } finally {
      setBusy(false);
    }
  };

  const saveSettings = async () => {
    setBusy(true);
    try {
      const next = await api<Settings>("PUT", "/api/desktop/settings", settings);
      setSettings(next);
      notify("Settings saved. Restart hosting to apply host-side changes.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not save settings.");
    } finally {
      setBusy(false);
    }
  };

  const checkMedia = async () => {
    setBusy(true);
    try {
      const result = await api<MediaInfo>("GET", "/api/desktop/media");
      setMedia(result);
      notify("Media check complete.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Media check failed.");
    } finally {
      setBusy(false);
    }
  };

  const revokeDevice = async (device: TrustedDevice) => {
    setBusy(true);
    try {
      await api("DELETE", "/api/desktop/host/trusted/" + encodeURIComponent(device.device_id));
      const next = await api<HostStatus>("GET", "/api/desktop/host");
      setHost(next);
      notify("Access revoked for " + device.name + ".");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not revoke that device.");
    } finally {
      setBusy(false);
    }
  };

  const copy = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      notify(label + " copied.");
    } catch {
      notify("Clipboard access was unavailable.");
    }
  };

  const navigate = (next: Page) => {
    setPage(next);
    setSearch("");
  };

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-mark"><span /></div>
          <div className="brand-word">lumen<span>.</span></div>
        </div>
        <div className="sidebar-caption">WORKSPACE</div>
        <nav className="nav-group" aria-label="Workspace">
          <NavButton active={page === "home"} icon={<Home size={17} />} label="Overview" onClick={() => navigate("home")} />
          <NavButton active={page === "devices"} icon={<LayoutGrid size={17} />} label="Computers" count={devices.length} onClick={() => navigate("devices")} />
        </nav>
        <div className="sidebar-caption sidebar-caption-spaced">THIS DEVICE</div>
        <nav className="nav-group" aria-label="This device">
          <NavButton active={page === "host"} icon={<MonitorUp size={17} />} label="Host settings" onClick={() => navigate("host")} />
          <NavButton active={page === "settings"} icon={<Settings2 size={17} />} label="Preferences" onClick={() => navigate("settings")} />
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-promo">
            <div className="promo-icon"><ShieldCheck size={17} /></div>
            <div>
              <strong>Private by design</strong>
              <span>Direct-first. Encrypted media.</span>
            </div>
          </div>
          <div className="service-state">
            <span className={serviceReady ? "status-pip online" : "status-pip"} />
            <span>{serviceReady ? "Desktop service running" : "Starting local service"}</span>
          </div>
          <div className="sidebar-version">LUMEN DESKTOP <span>0.4.0</span></div>
        </div>
      </aside>

      <main className="main-shell">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><ChevronRight size={14} /><strong>{pageTitle(page)}</strong></div>
          <div className="topbar-actions">
            <div className="topbar-status"><span className="status-pip online" /> Local service</div>
            <div className="topbar-divider" />
            <button className="icon-quiet" title="Refresh" onClick={() => void refresh()}><RefreshCw size={16} /></button>
            <div className="avatar">L</div>
          </div>
        </header>

        <div className="page-scroll">
          {page === "home" && (
            <Overview
              devices={devices}
              host={host}
              onNavigate={navigate}
              onAdd={() => setAddOpen(true)}
              onConnect={connectDevice}
            />
          )}
          {page === "devices" && (
            <DevicesPage
              devices={filteredDevices}
              query={search}
              setQuery={setSearch}
              onAdd={() => setAddOpen(true)}
              onConnect={connectDevice}
              onRemove={removeDevice}
              busy={busy}
            />
          )}
          {page === "host" && (
            <HostPage host={host} busy={busy} onToggle={toggleHost} onCopy={copy} onRevoke={revokeDevice} />
          )}
          {page === "settings" && (
            <SettingsPage
              settings={settings}
              setSettings={setSettings}
              media={media}
              busy={busy}
              onSave={saveSettings}
              onCheckMedia={checkMedia}
            />
          )}
        </div>
      </main>

      {addOpen && (
        <AddComputerModal
          busy={busy}
          onClose={() => setAddOpen(false)}
          onSubmit={addDevice}
        />
      )}
      {toast && <div className="toast"><Check size={16} />{toast}</div>}
    </div>
  );
}

function pageTitle(page: Page): string {
  return ({ home: "Overview", devices: "Computers", host: "Host settings", settings: "Preferences" })[page];
}

function NavButton(props: {
  active: boolean;
  icon: ReactNode;
  label: string;
  count?: number;
  onClick: () => void;
}) {
  return (
    <button className={"nav-item" + (props.active ? " active" : "")} onClick={props.onClick}>
      <span className="nav-icon">{props.icon}</span>
      <span>{props.label}</span>
      {props.count !== undefined && <span className="nav-count">{props.count}</span>}
    </button>
  );
}

function PageHeading(props: { eyebrow: string; title: string; subtitle: string; action?: ReactNode }) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{props.eyebrow}</div>
        <h1>{props.title}</h1>
        <p>{props.subtitle}</p>
      </div>
      {props.action && <div className="heading-action">{props.action}</div>}
    </div>
  );
}

function Overview(props: {
  devices: Device[];
  host: HostStatus;
  onNavigate: (page: Page) => void;
  onAdd: () => void;
  onConnect: (device: Device) => void;
}) {
  return (
    <div className="page-content overview-page">
      <section className="hero-panel">
        <div className="hero-copy">
          <div className="hero-kicker"><span className="kicker-star"><Sparkles size={13} /></span> YOUR DESKTOP, WITHOUT THE DISTANCE</div>
          <h1>Everything you need.<br /><span>Right where you left it.</span></h1>
          <p>Connect to your computers with a fast, private remote desktop experience. Your saved devices are always one click away.</p>
          <div className="hero-actions">
            <button className="button button-primary" onClick={props.onAdd}><Plus size={17} /> Add a computer</button>
            <button className="button button-secondary" onClick={() => props.onNavigate("host")}>Set up this PC <ArrowRight size={16} /></button>
          </div>
        </div>
        <div className="hero-visual" aria-hidden="true">
          <div className="visual-orbit orbit-one" />
          <div className="visual-orbit orbit-two" />
          <div className="visual-glow" />
          <div className="visual-monitor">
            <div className="monitor-top"><span /><span /><span /><i>SESSION READY</i></div>
            <div className="monitor-screen">
              <div className="screen-sidebar"><b /><b /><b /><b /></div>
              <div className="screen-main">
                <div className="screen-line wide" /><div className="screen-line medium" />
                <div className="screen-cards"><span /><span /><span /></div>
                <div className="screen-chart"><i /><i /><i /><i /><i /><i /><i /></div>
              </div>
            </div>
            <div className="monitor-stand" />
          </div>
          <div className="floating-chip chip-latency"><Zap size={13} /> Direct connection</div>
          <div className="floating-chip chip-lock"><LockKeyhole size={13} /> Encrypted stream</div>
        </div>
      </section>

      <div className="stat-grid">
        <StatCard icon={<Laptop size={18} />} label="SAVED COMPUTERS" value={String(props.devices.length).padStart(2, "0")} note="In your device library" />
        <StatCard
          icon={<MonitorUp size={18} />}
          label="THIS COMPUTER"
          value={props.host.running ? "Hosting" : "Not hosting"}
          note={props.host.running ? "Ready for a remote connection" : "Enable hosting when you need it"}
          accent={props.host.running}
        />
        <StatCard icon={<Network size={18} />} label="CONNECTION MODE" value="Direct first" note="TURN relay available as fallback" />
      </div>

      <div className="section-row">
        <div>
          <div className="eyebrow">YOUR LIBRARY</div>
          <h2>Recent computers</h2>
        </div>
        <button className="text-button" onClick={() => props.onNavigate("devices")}>View all <ChevronRight size={15} /></button>
      </div>

      {props.devices.length > 0 ? (
        <div className="device-grid">
          {props.devices.slice(0, 3).map((device) => (
            <DeviceCard key={device.device_id} device={device} onConnect={() => props.onConnect(device)} compact />
          ))}
        </div>
      ) : (
        <EmptyDevices onAdd={props.onAdd} />
      )}
    </div>
  );
}

function StatCard(props: { icon: ReactNode; label: string; value: string; note: string; accent?: boolean }) {
  return (
    <div className="stat-card">
      <div className="stat-top"><span className="stat-icon">{props.icon}</span><span className="stat-label">{props.label}</span></div>
      <div className={"stat-value" + (props.accent ? " stat-value-green" : "")}>{props.value}</div>
      <div className="stat-note">{props.note}</div>
    </div>
  );
}

function DevicesPage(props: {
  devices: Device[];
  query: string;
  setQuery: (value: string) => void;
  onAdd: () => void;
  onConnect: (device: Device) => void;
  onRemove: (device: Device) => void;
  busy: boolean;
}) {
  return (
    <div className="page-content">
      <PageHeading
        eyebrow="DEVICE LIBRARY"
        title="Your computers"
        subtitle="Your saved machines, ready to connect wherever you are."
        action={<button className="button button-primary" onClick={props.onAdd}><Plus size={17} /> Add computer</button>}
      />
      <div className="library-toolbar">
        <div className="search-field"><Search size={16} /><input value={props.query} onChange={(event) => props.setQuery(event.target.value)} placeholder="Search computers..." /></div>
        <div className="library-count"><span className="status-pip online" /> {props.devices.length} {props.devices.length === 1 ? "computer" : "computers"}</div>
      </div>
      {props.devices.length > 0 ? (
        <div className="device-grid library-grid">
          {props.devices.map((device) => (
            <DeviceCard
              key={device.device_id}
              device={device}
              onConnect={() => props.onConnect(device)}
              onRemove={() => props.onRemove(device)}
              busy={props.busy}
            />
          ))}
        </div>
      ) : (
        <EmptyDevices onAdd={props.onAdd} searched={Boolean(props.query.trim())} />
      )}
    </div>
  );
}

function DeviceCard(props: {
  device: Device;
  onConnect: () => void;
  onRemove?: () => void;
  compact?: boolean;
  busy?: boolean;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const localAddress = /^https?:\/\/(localhost|127\.|192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/i.test(props.device.address);
  return (
    <article className="device-card">
      <div className="device-card-top">
        <div className="device-art"><Monitor size={23} strokeWidth={1.6} /><span /></div>
        <div className="device-menu-wrap">
          <span className="connection-tag">{localAddress ? <><Wifi size={12} /> LOCAL</> : <><Globe2 size={12} /> REMOTE</>}</span>
          {props.onRemove && (
            <button className="card-menu-button" onClick={() => setMenuOpen((value) => !value)} aria-label="Computer actions"><span>···</span></button>
          )}
          {menuOpen && props.onRemove && (
            <div className="card-menu">
              <button onClick={() => { setMenuOpen(false); props.onRemove?.(); }} disabled={props.busy}><Trash2 size={14} /> Remove computer</button>
            </div>
          )}
        </div>
      </div>
      <div className="device-title-row"><h3>{props.device.name}</h3><span className="ready-dot" /></div>
      <div className="device-address">{props.device.address}</div>
      {props.device.host_id && <div className="device-host-id">Host ID · {props.device.host_id}</div>}
      <div className="device-card-bottom">
        <div className="device-ready"><span className="status-pip online" /> Saved device</div>
        <button className="connect-button" onClick={props.onConnect}>Connect <ArrowRight size={15} /></button>
      </div>
    </article>
  );
}

function EmptyDevices(props: { onAdd: () => void; searched?: boolean }) {
  return (
    <div className="empty-panel">
      <div className="empty-icon"><Monitor size={26} /></div>
      <h3>{props.searched ? "No matching computers" : "Your library is waiting"}</h3>
      <p>{props.searched ? "Try another name, address or Host ID." : "Add your first computer using its LAN address or your own Lumen relay URL. Pair once, then reconnect without entering the code again."}</p>
      {!props.searched && <button className="button button-primary" onClick={props.onAdd}><Plus size={16} /> Add your first computer</button>}
    </div>
  );
}

function HostPage(props: {
  host: HostStatus;
  busy: boolean;
  onToggle: () => void;
  onCopy: (value: string, label: string) => void;
  onRevoke: (device: TrustedDevice) => void;
}) {
  return (
    <div className="page-content">
      <PageHeading
        eyebrow="SHARE THIS MACHINE"
        title="Host this PC"
        subtitle="Allow another device to connect to this computer. You control access and can revoke paired devices at any time."
        action={(
          <button className={"button " + (props.host.running ? "button-stop" : "button-primary")} onClick={props.onToggle} disabled={props.busy}>
            <Power size={16} /> {props.host.running ? "Stop hosting" : "Start hosting"}
          </button>
        )}
      />
      <div className={"host-banner" + (props.host.running ? " host-banner-active" : "")}>
        <div className="host-banner-icon"><Radio size={21} /></div>
        <div className="host-banner-copy">
          <strong>{props.host.running ? "Your computer is available" : "This computer is not sharing yet"}</strong>
          <span>{props.host.running ? "Share the connection details below with a device you trust." : "Start hosting to create a pairing code and local connection addresses."}</span>
        </div>
        <div className={"host-state-pill" + (props.host.running ? " active" : "")}><span className="status-pip" /> {props.host.running ? "HOST ACTIVE" : "OFFLINE"}</div>
      </div>

      {props.host.running ? (
        <>
          <div className="host-detail-grid">
            <div className="detail-card pairing-card">
              <div className="detail-label">ONE-TIME PAIRING CODE</div>
              <div className="pairing-code">{props.host.pairing_code}</div>
              <p>Enter this code on the device connecting for the first time. Lumen will save a private device token afterwards.</p>
              <button className="button button-secondary button-full" onClick={() => props.onCopy(props.host.pairing_code, "Pairing code")}><Copy size={15} /> Copy pairing code</button>
            </div>
            <div className="detail-card">
              <div className="detail-label">HOST IDENTIFIER</div>
              <div className="host-identifier">{props.host.host_id}</div>
              <p>Use this identifier when adding this computer through your internet relay.</p>
              <button className="button button-secondary button-full" onClick={() => props.onCopy(props.host.host_id, "Host ID")}><Copy size={15} /> Copy Host ID</button>
            </div>
          </div>

          <div className="section-row section-row-tight">
            <div><div className="eyebrow">CONNECTION ADDRESSES</div><h2>Connect over your network</h2></div>
          </div>
          <div className="address-list">
            {props.host.urls.map((url) => (
              <div className="address-row" key={url}>
                <span className="address-icon">{url.startsWith("http://") ? <Wifi size={16} /> : <Globe2 size={16} />}</span>
                <span className="address-value">{url}</span>
                <button className="icon-quiet" onClick={() => props.onCopy(url, "Address")} title="Copy address"><Copy size={15} /></button>
              </div>
            ))}
          </div>

          <div className="section-row section-row-tight trusted-heading">
            <div><div className="eyebrow">ACCESS CONTROL</div><h2>Trusted devices <span className="inline-count">{props.host.trusted_devices.length}</span></h2></div>
          </div>
          <div className="trusted-list">
            {props.host.trusted_devices.length === 0 ? (
              <div className="trusted-empty"><ShieldCheck size={20} /><span>No devices paired yet. The first successful connection will appear here.</span></div>
            ) : props.host.trusted_devices.map((device) => (
              <div className="trusted-row" key={device.device_id}>
                <div className="trusted-device-icon"><Laptop size={17} /></div>
                <div className="trusted-device-meta"><strong>{device.name}</strong><span>Paired {device.paired_at ? new Date(device.paired_at * 1000).toLocaleDateString() : "recently"}</span></div>
                <span className="trusted-tag"><Check size={12} /> TRUSTED</span>
                <button className="revoke-button" onClick={() => props.onRevoke(device)}>Revoke</button>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="host-setup-grid">
          <SetupStep icon={<Network size={18} />} number="01" title="Start the host" text="Lumen starts its local streaming and pairing service on this computer." />
          <SetupStep icon={<LockKeyhole size={18} />} number="02" title="Pair once" text="Use the temporary code on your viewer. Each trusted device receives its own revocable token." />
          <SetupStep icon={<Zap size={18} />} number="03" title="Connect directly" text="Use your LAN address for the quickest path, or configure your own relay for internet access." />
        </div>
      )}
    </div>
  );
}

function SetupStep(props: { icon: ReactNode; number: string; title: string; text: string }) {
  return (
    <div className="setup-step">
      <div className="setup-step-icon">{props.icon}</div>
      <div className="setup-step-number">{props.number}</div>
      <h3>{props.title}</h3>
      <p>{props.text}</p>
    </div>
  );
}

function SettingsPage(props: {
  settings: Settings;
  setSettings: (value: Settings) => void;
  media: MediaInfo | null;
  busy: boolean;
  onSave: () => void;
  onCheckMedia: () => void;
}) {
  const update = (patch: Partial<Settings>) => props.setSettings({ ...props.settings, ...patch });
  return (
    <div className="page-content">
      <PageHeading eyebrow="PERSONALISE LUMEN" title="Preferences" subtitle="Tune how this computer hosts, captures and connects to other devices." />
      <div className="settings-layout">
        <div className="settings-column">
          <section className="settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon"><Signal size={18} /></div><div><h2>Network</h2><p>Configure how this computer is reached.</p></div></div>
            <div className="settings-field">
              <label htmlFor="host-port">Host port</label>
              <input id="host-port" type="number" min={1024} max={65535} value={props.settings.host_port} onChange={(event) => update({ host_port: Number(event.target.value) })} />
              <span>Local host service port. Default: 47821.</span>
            </div>
            <div className="settings-field">
              <label htmlFor="relay-url">Rendezvous relay URL</label>
              <input id="relay-url" type="url" placeholder="https://relay.example.com" value={props.settings.relay_url} onChange={(event) => update({ relay_url: event.target.value })} />
              <span>Use your own Lumen VPS relay for connections over the internet.</span>
            </div>
          </section>

          <section className="settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon"><Monitor size={18} /></div><div><h2>Host permissions</h2><p>Choose what a connected viewer can do.</p></div></div>
            <SettingToggle
              checked={props.settings.allow_input}
              onChange={(value) => update({ allow_input: value })}
              title="Remote keyboard and mouse"
              description="Allow a connected viewer to control this computer. The viewer must also enable control."
            />
            <SettingToggle
              checked={props.settings.capture_audio}
              onChange={(value) => update({ capture_audio: value })}
              title="Stream system audio"
              description="Include this computer's audio output in the remote session when supported."
            />
          </section>

          <section className="settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon"><SlidersHorizontal size={18} /></div><div><h2>Video quality</h2><p>Choose the capture width and encoder strategy.</p></div></div>
            <div className="settings-field">
              <label htmlFor="video-encoder">Video encoder</label>
              <select id="video-encoder" value={props.settings.video_encoder} onChange={(event) => update({ video_encoder: event.target.value })}>
                <option value="auto">Automatic (recommended)</option>
                <option value="software">Software H.264</option>
                <option value="nvenc">NVIDIA NVENC</option>
                <option value="qsv">Intel Quick Sync</option>
                <option value="amf">AMD AMF</option>
                <option value="vaapi">Linux VAAPI</option>
                <option value="videotoolbox">Apple VideoToolbox</option>
              </select>
              <span>Automatic mode probes available encoders and falls back to software.</span>
            </div>
            <div className="settings-field">
              <label htmlFor="max-width">Maximum capture width</label>
              <select id="max-width" value={props.settings.max_width} onChange={(event) => update({ max_width: Number(event.target.value) })}>
                <option value={1280}>1280 px · 720p class</option>
                <option value={1920}>1920 px · 1080p</option>
                <option value={2560}>2560 px · 1440p</option>
                <option value={3840}>3840 px · 4K</option>
              </select>
              <span>Actual resolution depends on the display and host capture backend.</span>
            </div>
          </section>
          <div className="settings-actions"><span>Changes are stored on this computer.</span><button className="button button-primary" onClick={props.onSave} disabled={props.busy}><Check size={16} /> Save preferences</button></div>
        </div>

        <aside className="settings-side">
          <div className="media-card">
            <div className="media-card-top"><div className="media-icon"><Cpu size={18} /></div><span className="media-live">SYSTEM CHECK</span></div>
            <h3>Media capabilities</h3>
            <p>Check which video encoders and audio output devices this computer exposes to Lumen.</p>
            <button className="button button-secondary button-full" onClick={props.onCheckMedia} disabled={props.busy}><Activity size={15} /> Run media check</button>
            {props.media && (
              <div className="media-results">
                <MediaResult label="FFmpeg" value={props.media.ffmpeg ? props.media.ffmpeg.split(/[\\/]/).pop() || props.media.ffmpeg : "Not found"} />
                <MediaResult label="Hardware encoders" value={props.media.hardware_encoders?.join(", ") || "None detected"} />
                <MediaResult label="Audio output" value={props.media.audio_output || props.media.audio_error || "Not detected"} />
              </div>
            )}
          </div>
          <div className="privacy-card">
            <ShieldCheck size={19} />
            <h3>Your connection, your control.</h3>
            <p>Media uses WebRTC DTLS-SRTP encryption. A TURN server only forwards encrypted packets when a direct connection cannot be established.</p>
          </div>
          <div className="help-card"><CircleHelp size={17} /><span>Host-side changes apply the next time hosting starts. Stop and start the host after saving.</span></div>
        </aside>
      </div>
    </div>
  );
}

function SettingToggle(props: {
  checked: boolean;
  onChange: (value: boolean) => void;
  title: string;
  description: string;
}) {
  return (
    <div className="setting-toggle-row">
      <div><strong>{props.title}</strong><span>{props.description}</span></div>
      <button
        type="button"
        role="switch"
        aria-checked={props.checked}
        className={"switch" + (props.checked ? " switch-on" : "")}
        onClick={() => props.onChange(!props.checked)}
      ><i /></button>
    </div>
  );
}

function MediaResult(props: { label: string; value: string }) {
  return <div className="media-result"><span>{props.label}</span><strong>{props.value}</strong></div>;
}

function AddComputerModal(props: {
  busy: boolean;
  onClose: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>, values: { name: string; address: string; host_id: string }) => void;
}) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [hostId, setHostId] = useState("");
  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) props.onClose(); }}>
      <form className="add-modal" onSubmit={(event) => props.onSubmit(event, { name, address, host_id: hostId })}>
        <div className="modal-head">
          <div><div className="eyebrow">DEVICE LIBRARY</div><h2>Add a computer</h2><p>Save a host on your network or through your Lumen relay.</p></div>
          <button type="button" className="icon-quiet" onClick={props.onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-fields">
          <label>Computer name<input autoFocus required maxLength={64} value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Gaming PC" /></label>
          <label>Host or relay address<input required type="url" value={address} onChange={(event) => setAddress(event.target.value)} placeholder="http://192.168.1.20:47821" /></label>
          <label>Host ID <span className="optional-label">OPTIONAL · FOR RELAY CONNECTIONS</span><input value={hostId} onChange={(event) => setHostId(event.target.value)} maxLength={20} placeholder="e.g. a1b2c3d4e5f6" /></label>
        </div>
        <div className="modal-note"><LockKeyhole size={15} /> Pairing happens the first time you connect. Lumen never asks you to create an account.</div>
        <div className="modal-actions"><button type="button" className="button button-secondary" onClick={props.onClose}>Cancel</button><button type="submit" className="button button-primary" disabled={props.busy || !name.trim() || !address.trim()}><Plus size={16} /> Save computer</button></div>
      </form>
    </div>
  );
}

export default App;
