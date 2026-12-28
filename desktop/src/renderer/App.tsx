import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Copy, Monitor, MonitorUp, Pencil, Play, Plus, Settings2, Trash2, X } from "lucide-react";
import lumenMark from "../../../lumen/static/lumen-mark.svg";

type Page = "computers" | "host" | "settings";
type Device = { device_id: string; name: string; address: string; host_id: string };
type Nearby = { host_id: string; name: string; address: string };
type Settings = {
  host_port: number;
  relay_mode: "official" | "custom" | "off";
  relay_url: string;
  host_name: string;
  autostart_host: boolean;
  allow_input: boolean;
  capture_audio: boolean;
  video_encoder: string;
  max_width: number;
  fps: number;
  bitrate_kbps: number;
  official_relay_url: string;
  effective_relay_url: string;
  default_host_name: string;
};
type HostStatus = {
  running: boolean;
  host_id: string;
  pairing_code: string;
  urls: string[];
  relay_state: string;
  viewers: number;
  trusted_devices: { device_id: string; name: string; paired_at: number }[];
};
type Media = { ffmpeg?: string; hardware_encoders?: string[]; audio_output?: string; audio_error?: string };
type Notice = { text: string; error?: boolean };
type Run = <T>(task: () => Promise<T>, success?: string) => Promise<T | undefined>;

const api = <T,>(method: "GET" | "POST" | "PUT" | "DELETE", endpoint: string, body?: unknown) =>
  window.lumen.api<T>(method, "/api/desktop/" + endpoint, body);

const PRESENCE: Record<string, string> = { online: "Online", offline: "Offline", busy: "In a session", unknown: "Status unknown" };

export default function App() {
  const [page, setPage] = useState<Page>("computers");
  const [devices, setDevices] = useState<Device[]>([]);
  const [presence, setPresence] = useState<Record<string, string>>({});
  const [settings, setSettings] = useState<Settings | null>(null);
  const [host, setHost] = useState<HostStatus | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number>(0);

  const notify = useCallback((text: string, error = false) => {
    window.clearTimeout(timer.current);
    setNotice({ text, error });
    timer.current = window.setTimeout(() => setNotice(null), error ? 7000 : 3000);
  }, []);

  const run: Run = useCallback(async (task, success) => {
    setBusy(true);
    try {
      const result = await task();
      if (success) notify(success);
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      notify(message.replace(/^Error invoking remote method '[^']+': (Error: )?/, ""), true);
      return undefined;
    } finally {
      setBusy(false);
    }
  }, [notify]);

  const refresh = useCallback(() => run(async () => {
    const [nextDevices, nextSettings, nextHost] = await Promise.all([
      api<Device[]>("GET", "devices"),
      api<Settings>("GET", "settings"),
      api<HostStatus>("GET", "host")
    ]);
    setDevices(nextDevices);
    setSettings(nextSettings);
    setHost(nextHost);
  }), [run]);

  useEffect(() => { void refresh(); }, [refresh]);

  useEffect(() => {
    const poll = () => {
      api<HostStatus>("GET", "host").then(setHost).catch(() => undefined);
    };
    const id = window.setInterval(poll, 3000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const poll = () => {
      api<Record<string, string>>("GET", "presence").then(setPresence).catch(() => undefined);
    };
    poll();
    const id = window.setInterval(poll, 10000);
    return () => window.clearInterval(id);
  }, [devices]);

  const tabs: [Page, string, ReactNode][] = [
    ["computers", "Computers", <Monitor size={17} />],
    ["host", "This computer", <MonitorUp size={17} />],
    ["settings", "Settings", <Settings2 size={17} />]
  ];

  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <div className="brand"><img src={lumenMark} alt="" /><span>lumen</span></div>
        {tabs.map(([id, label, icon]) => (
          <button key={id} className="tab" aria-current={page === id ? "page" : undefined} onClick={() => setPage(id)}>
            {icon}{label}
          </button>
        ))}
        <div className="version">Version {__APP_VERSION__}</div>
        <div className="rail-status">
          <span className={"dot " + (host?.running ? "online" : "")} />
          {host?.running ? (host.viewers ? "Someone is connected" : "Ready for connections") : "Hosting is off"}
        </div>
      </nav>

      <main className="page">
        {!settings || !host ? (
          <div className="empty"><p>Starting Lumen…</p><button className="btn" onClick={() => void refresh()}>Try again</button></div>
        ) : page === "computers" ? (
          <Computers host={host} openHost={() => setPage("host")} setHost={setHost} notify={notify} devices={devices} presence={presence} settings={settings} busy={busy} run={run} reload={refresh} openSettings={() => setPage("settings")} />
        ) : page === "host" ? (
          <ThisComputer host={host} settings={settings} setHost={setHost} busy={busy} run={run} notify={notify} />
        ) : (
          <SettingsPage settings={settings} busy={busy} run={run} onSaved={(next) => { setSettings(next); void refresh(); }} />
        )}
      </main>

      {notice && <div className={"notice" + (notice.error ? " notice-error" : "")} role={notice.error ? "alert" : "status"}>{notice.text}</div>}
    </div>
  );
}

function Computers(props: {
  devices: Device[];
  presence: Record<string, string>;
  settings: Settings;
  busy: boolean;
  run: Run;
  reload: () => void;
  openSettings: () => void;
  host: HostStatus;
  setHost: (host: HostStatus) => void;
  openHost: () => void;
  notify: (text: string, error?: boolean) => void;
}) {
  const [editing, setEditing] = useState<Device | "new" | null>(null);
  const [removing, setRemoving] = useState("");
  const [nearby, setNearby] = useState<Nearby[]>([]);
  const [adding, setAdding] = useState<Nearby | null>(null);

  useEffect(() => {
    let active = true;
    const poll = () => {
      api<Nearby[]>("GET", "discover").then((found) => active && setNearby(found)).catch(() => undefined);
    };
    poll();
    const id = window.setInterval(poll, 6000);
    return () => { active = false; window.clearInterval(id); };
  }, []);

  const unsaved = nearby.filter((found) => !props.devices.some((device) => device.host_id === found.host_id));
  // Without a relay, a saved computer is reached at whatever address it has on the network right now.
  const nearbyAddress = (device: Device) =>
    device.address || (props.settings.effective_relay_url ? "" : nearby.find((found) => found.host_id === device.host_id)?.address ?? "");

  const connect = (device: Partial<Device> & { name: string; code?: string }) =>
    props.run(() => window.lumen.openSession({ ...device, relay: props.settings.effective_relay_url }));

  const remove = async (device: Device) => {
    await props.run(() => api("DELETE", "devices/" + encodeURIComponent(device.device_id)), device.name + " removed.");
    props.reload();
  };

  return (
    <>
      <header className="page-head">
        <h1>Computers</h1>
        <button className="btn btn-primary" onClick={() => setEditing("new")}><Plus size={16} />Add computer</button>
      </header>
      {!props.settings.effective_relay_url && (
        <div className="callout">
          <span>{props.settings.relay_mode === "off" ? "Internet connections are off." : "This build has no shared relay address yet."} Only LAN addresses will connect.</span>
          <button className="btn" onClick={props.openSettings}>Set up a relay</button>
        </div>
      )}
      <div className="home">
        <div className="home-main">
          {props.devices.length === 0 ? (
            <div className="empty">
              <h2>No computers yet</h2>
              <p>Open Lumen on the computer you want to control and start hosting. On the same network it shows up here by itself.</p>
              <button className="btn" onClick={() => setEditing("new")}><Plus size={16} />Add by Host ID</button>
            </div>
          ) : (
            <ul className="tiles">
              {props.devices.map((device) => {
                const state = props.presence[device.device_id] ?? "unknown";
                return (
                  <li key={device.device_id} className={"tile " + state}>
                    <button className="screen" title={"Connect to " + device.name} onClick={() => void connect({ ...device, address: nearbyAddress(device) })}>
                      <Play size={22} /><span>Connect</span>
                    </button>
                    <div className="tile-info">
                      <div className="grow">
                        <strong>{device.name}</strong>
                        <span><i className={"dot " + state} />{PRESENCE[state]}</span>
                      </div>
                      {removing === device.device_id ? (
                        <>
                          <button className="btn btn-danger" disabled={props.busy} onClick={() => void remove(device)}>Remove</button>
                          <button className="btn" onClick={() => setRemoving("")}>Keep</button>
                        </>
                      ) : (
                        <>
                          <button className="btn btn-icon btn-quiet" aria-label={"Edit " + device.name} title="Edit" onClick={() => setEditing(device)}><Pencil size={15} /></button>
                          <button className="btn btn-icon btn-quiet" aria-label={"Remove " + device.name} title="Remove" onClick={() => setRemoving(device.device_id)}><Trash2 size={15} /></button>
                        </>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {unsaved.length > 0 && (
            <>
              <h2>On your network</h2>
              <ul className="list">
                {unsaved.map((found) => (
                  <li key={found.host_id} className="list-row">
                    <div className="screen-glyph"><Monitor size={20} /></div>
                    <div className="grow">
                      <strong>{found.name}</strong>
                      <span><i className="dot online" />{found.address}</span>
                    </div>
                    <button className="btn btn-primary" onClick={() => { setAdding(found); setEditing("new"); }}>Pair</button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
        <ShareCard {...props} />
      </div>
      {editing && (
        <ComputerDialog
          device={editing === "new" ? null : editing}
          nearby={editing === "new" ? adding : null}
          busy={props.busy}
          onClose={() => { setEditing(null); setAdding(null); }}
          onSave={async ({ code, ...values }, andConnect) => {
            const found = editing === "new" ? adding : null;
            // With a relay, save only the Host ID so it also works away from home.
            const toSave = found && !props.settings.effective_relay_url ? { ...values, address: found.address } : values;
            const saved = await props.run(() => api<Device>("POST", "devices", toSave), "Computer saved.");
            if (!saved) return;
            setEditing(null);
            setAdding(null);
            props.reload();
            if (andConnect) void connect({ ...saved, code, address: found?.address ?? saved.address });
          }}
        />
      )}
    </>
  );
}

function ShareCard(props: {
  host: HostStatus;
  settings: Settings;
  busy: boolean;
  run: Run;
  setHost: (host: HostStatus) => void;
  openHost: () => void;
  notify: (text: string, error?: boolean) => void;
}) {
  const { host } = props;
  const toggle = async () => {
    const next = await props.run(() => api<HostStatus>("POST", host.running ? "host/stop" : "host/start"), host.running ? "Hosting stopped." : "Hosting started.");
    if (next) props.setHost(next);
  };
  const copy = () =>
    navigator.clipboard.writeText(`Lumen Host ID: ${host.host_id}\nPairing code: ${host.pairing_code}`)
      .then(() => props.notify("Connection details copied."), () => props.notify("Clipboard is unavailable.", true));

  return (
    <aside className="share">
      <h2>{props.settings.host_name || props.settings.default_host_name}</h2>
      <p className="status-line"><i className={"dot " + (host.running ? "online" : "")} />{!host.running ? "Not shared" : host.viewers ? "Someone is connected" : "Ready for connections"}</p>
      {host.running ? (
        <>
          <dl>
            <dt>Host ID</dt><dd>{host.host_id}</dd>
            <dt>Pairing code</dt><dd>{host.pairing_code}</dd>
          </dl>
          <button className="btn btn-primary" onClick={() => void copy()}><Copy size={14} />Copy both</button>
          <button className="btn" onClick={props.openHost}>Paired devices and addresses</button>
          <button className="btn btn-danger" disabled={props.busy} onClick={() => void toggle()}>Stop hosting</button>
        </>
      ) : (
        <>
          <p className="muted">Start hosting to control this computer from another one.</p>
          <button className="btn btn-primary" disabled={props.busy} onClick={() => void toggle()}>Start hosting</button>
        </>
      )}
    </aside>
  );
}

function ComputerDialog(props: {
  device: Device | null;
  nearby: Nearby | null;
  busy: boolean;
  onClose: () => void;
  onSave: (values: { device_id: string; name: string; address: string; host_id: string; code: string }, andConnect: boolean) => void;
}) {
  const [name, setName] = useState(props.device?.name ?? props.nearby?.name ?? "");
  const [hostId, setHostId] = useState(props.device?.host_id ?? props.nearby?.host_id ?? "");
  const [address, setAddress] = useState(props.device?.address ?? "");
  const [code, setCode] = useState("");
  const close = props.onClose;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    props.onSave({
      device_id: props.device?.device_id ?? "",
      name: name.trim(),
      address: address.trim(),
      host_id: hostId.trim().toLowerCase(),
      code: code.trim()
    }, !props.device);
  };

  return (
    <div className="backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
      <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title" onSubmit={submit}>
        <header>
          <h2 id="dialog-title">{props.device ? "Edit computer" : "Add a computer"}</h2>
          <button type="button" className="btn btn-icon" aria-label="Close" onClick={close}><X size={16} /></button>
        </header>
        <Field label="Name"><input type="text" autoFocus required maxLength={64} value={name} onChange={(e) => setName(e.target.value)} placeholder="Gaming PC" /></Field>
        <Field label="Host ID" hint="Shown under “This computer” on the other machine."><input type="text" className="mono" maxLength={20} value={hostId} onChange={(e) => setHostId(e.target.value)} placeholder="a1b2c3d4e5f6" /></Field>
        {!props.device && (
          <Field label="Pairing code" hint="Needed the first time only. It changes once used."><input type="text" className="mono" maxLength={14} autoFocus={Boolean(props.nearby)} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="ABCD-EFGH-JKLM" /></Field>
        )}
        <details open={Boolean(address)}>
          <summary>Advanced: LAN or relay address</summary>
          <Field label="Address" hint="A LAN address connects without any relay. With a Host ID as well, leave this empty to use your relay."><input type="url" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="http://192.168.1.20:47821" /></Field>
        </details>
        <footer>
          <button type="button" className="btn" onClick={close}>Cancel</button>
          <button className="btn btn-primary" disabled={props.busy || !name.trim() || (!hostId.trim() && !address.trim())}>{props.device ? "Save" : "Save and connect"}</button>
        </footer>
      </form>
    </div>
  );
}

function ThisComputer(props: {
  host: HostStatus;
  settings: Settings;
  setHost: (host: HostStatus) => void;
  busy: boolean;
  run: Run;
  notify: (text: string, error?: boolean) => void;
}) {
  const { host, run } = props;
  const update = async (task: () => Promise<HostStatus>, success: string) => {
    const next = await run(task, success);
    if (next) props.setHost(next);
  };
  const copy = (value: string, label: string) =>
    navigator.clipboard.writeText(value).then(() => props.notify(label + " copied."), () => props.notify("Clipboard is unavailable.", true));

  const relayText = host.relay_state === "online" ? "Reachable over the internet"
    : host.relay_state === "connecting" ? "Connecting to the relay…"
      : host.relay_state === "off" ? "LAN only (no relay)" : host.relay_state;

  return (
    <>
      <header className="page-head">
        <h1>This computer</h1>
        <button
          className={"btn " + (host.running ? "btn-danger" : "btn-primary")}
          disabled={props.busy}
          onClick={() => void update(() => api<HostStatus>("POST", host.running ? "host/stop" : "host/start"), host.running ? "Hosting stopped." : "Hosting started.")}
        >
          {host.running ? "Stop hosting" : "Start hosting"}
        </button>
      </header>

      {!host.running ? (
        <div className="empty">
          <h2>Hosting is off</h2>
          <p>Start hosting to control this computer from another one. {props.settings.allow_input ? "" : "Viewers can only watch until you turn on remote control in Settings."}</p>
        </div>
      ) : (
        <>
          <div className="codes">
            <div>
              <span>Host ID</span>
              <output>{host.host_id}</output>
              <button className="btn" onClick={() => void copy(host.host_id, "Host ID")}><Copy size={14} />Copy</button>
            </div>
            <div>
              <span>Pairing code</span>
              <output>{host.pairing_code}</output>
              <button className="btn" onClick={() => void copy(host.pairing_code, "Pairing code")}><Copy size={14} />Copy</button>
              <button className="btn" disabled={props.busy} title="A new code is also made after each pairing. Paired devices stay paired." onClick={() => void update(() => api<HostStatus>("POST", "host/new-code"), "New pairing code created.")}>New code</button>
            </div>
          </div>
          <div className="actions invite"><button className="btn btn-primary" onClick={() => void copy(`Lumen Host ID: ${host.host_id}\nPairing code: ${host.pairing_code}`, "Connection details")}><Copy size={14} />Copy both</button></div>
          <p className="status-line"><i className={"dot " + (host.relay_state === "online" ? "online" : "")} />{relayText}</p>

          <h2>LAN addresses</h2>
          <ul className="list">
            {host.urls.filter((url) => !url.includes("127.0.0.1")).map((url) => (
              <li key={url} className="list-row">
                <code className="grow">{url}</code>
                <button className="btn btn-icon" aria-label={"Copy " + url} onClick={() => void copy(url, "Address")}><Copy size={14} /></button>
              </li>
            ))}
          </ul>

          <History run={run} />
          <h2>Paired devices</h2>
          {host.trusted_devices.length === 0 ? <p className="muted">None yet. A device appears here after it first connects.</p> : (
            <ul className="list">
              {host.trusted_devices.map((device) => (
                <li key={device.device_id} className="list-row">
                  <div className="grow"><strong>{device.name}</strong><span>Paired {new Date(device.paired_at * 1000).toLocaleDateString()}</span></div>
                  <button className="btn btn-danger" disabled={props.busy} onClick={async () => {
                    await run(() => api("DELETE", "host/trusted/" + encodeURIComponent(device.device_id)), "Access removed for " + device.name + ".");
                    const next = await run(() => api<HostStatus>("GET", "host"));
                    if (next) props.setHost(next);
                  }}>Revoke</button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </>
  );
}

function SettingsPage(props: { settings: Settings; busy: boolean; run: Run; onSaved: (next: Settings) => void }) {
  const [draft, setDraft] = useState(props.settings);
  const [relayTest, setRelayTest] = useState("");
  const [media, setMedia] = useState<Media | null>(null);
  const set = (patch: Partial<Settings>) => setDraft((current) => ({ ...current, ...patch }));
  const changed = JSON.stringify(draft) !== JSON.stringify(props.settings);
  const relayUrl = draft.relay_mode === "custom" ? draft.relay_url : draft.official_relay_url;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const next = await props.run(() => api<Settings>("PUT", "settings", draft), "Settings saved.");
    if (next) { setDraft(next); props.onSaved(next); }
  };

  const testRelay = async () => {
    setRelayTest("Testing…");
    const result = await props.run(() => api<{ latency_ms: number; relaying: boolean }>("POST", "relay/test", { url: relayUrl }));
    setRelayTest(result ? `${result.latency_ms} ms · ${result.relaying ? "can relay the stream if needed" : "signalling only, no stream relay"}` : "");
  };

  return (
    <form onSubmit={(event) => void save(event)}>
      <header className="page-head">
        <h1>Settings</h1>
        <div className="actions">
          {changed && <button type="button" className="btn" onClick={() => setDraft(props.settings)}>Discard</button>}
          <button className="btn btn-primary" disabled={!changed || props.busy}>Save changes</button>
        </div>
      </header>

      <div className="settings-grid">
      <UpdateSection run={props.run} />
      <StartupSection run={props.run} onStartOnBoot={async () => {
        if (props.settings.autostart_host) return;
        const next = await props.run(() => api<Settings>("PUT", "settings", { ...props.settings, autostart_host: true }));
        if (next) { set({ autostart_host: true }); props.onSaved(next); }
      }} />

      <Section title="Connection" note="The relay introduces your two computers. The stream goes directly between them (IPv6 or UDP hole punching) and only passes through the relay if that fails.">
        <div className="choices" role="radiogroup" aria-label="Relay">
          {([
            ["official", "Lumen relay", "Free, shared, nothing to set up"],
            ["custom", "My own relay", "A server you run, ideally close to you"],
            ["off", "LAN only", "No internet connections"]
          ] as const).map(([value, title, text]) => (
            <label key={value} className="choice">
              <input type="radio" name="relay" checked={draft.relay_mode === value} onChange={() => { set({ relay_mode: value }); setRelayTest(""); }} />
              <strong>{title}</strong><span>{text}</span>
            </label>
          ))}
        </div>
        {draft.relay_mode === "custom" && (
          <Field label="Relay address" hint="Use the same address on both computers. See deploy/README.md to host one."><input type="url" required value={draft.relay_url} onChange={(e) => set({ relay_url: e.target.value })} placeholder="https://relay.example.com" /></Field>
        )}
        {draft.relay_mode === "official" && !draft.official_relay_url && <p className="warn">No shared relay address is set in this build.</p>}
        {draft.relay_mode !== "off" && relayUrl && (
          <div className="actions"><button type="button" className="btn" disabled={props.busy} onClick={() => void testRelay()}>Test relay</button><span className="muted">{relayTest}</span></div>
        )}
      </Section>

      <Section title="Hosting" note="Applied immediately on save. A connected viewer is disconnected.">
        <Field label="Computer name"><input type="text" maxLength={64} value={draft.host_name} onChange={(e) => set({ host_name: e.target.value })} placeholder={draft.default_host_name} /></Field>
        <Check checked={draft.autostart_host} onChange={(v) => set({ autostart_host: v })} label="Start hosting when Lumen opens" />
        <Check checked={draft.allow_input} onChange={(v) => set({ allow_input: v })} label="Allow remote control and clipboard" hint="Off means viewers can only watch." />
        <Check checked={draft.capture_audio} onChange={(v) => set({ capture_audio: v })} label="Stream this computer's sound" />
      </Section>

      <Section title="Stream quality" note="The limits and defaults for this computer. Viewers can change them during a session.">
        <div className="columns">
          <Field label="Maximum resolution"><select value={draft.max_width} onChange={(e) => set({ max_width: Number(e.target.value) })}>
            <option value={1280}>720p</option><option value={1920}>1080p</option><option value={2560}>1440p</option><option value={3840}>4K</option><option value={7680}>Native</option>
          </select></Field>
          <Field label="Maximum frame rate"><select value={draft.fps} onChange={(e) => set({ fps: Number(e.target.value) })}>
            {[30, 60, 90, 120].map((v) => <option key={v} value={v}>{v} fps</option>)}
          </select></Field>
          <Field label="Starting bitrate"><select value={draft.bitrate_kbps} onChange={(e) => set({ bitrate_kbps: Number(e.target.value) })}>
            {[5, 10, 15, 25, 40, 60, 100].map((v) => <option key={v} value={v * 1000}>{v} Mbps</option>)}
          </select></Field>
          <Field label="Encoder"><select value={draft.video_encoder} onChange={(e) => set({ video_encoder: e.target.value })}>
            <option value="auto">Automatic</option><option value="nvenc">NVIDIA NVENC</option><option value="qsv">Intel Quick Sync</option><option value="amf">AMD AMF</option><option value="vaapi">Linux VAAPI</option><option value="videotoolbox">Apple VideoToolbox</option><option value="software">Software (x264)</option>
          </select></Field>
        </div>
        <div className="actions"><button type="button" className="btn" disabled={props.busy} onClick={async () => {
          const result = await props.run(() => api<Media>("GET", "media"));
          if (result) setMedia(result);
        }}>Check my hardware</button></div>
        {media && (
          <p className="muted">
            GPU encoders in FFmpeg: {media.hardware_encoders?.join(", ") || "none"}. Sound output: {media.audio_output || media.audio_error || "not found"}.
          </p>
        )}
      </Section>

      <Section title="Network port">
        <Field label="Host port" hint="Used for LAN connections. Default 47821."><input type="number" min={1024} max={65535} value={draft.host_port} onChange={(e) => set({ host_port: Number(e.target.value) })} /></Field>
      </Section>
      </div>
    </form>
  );
}

type AppPrefs = Awaited<ReturnType<Window["lumen"]["appPrefs"]>>;

function StartupSection(props: { run: Run; onStartOnBoot: () => void }) {
  const [prefs, setPrefs] = useState<AppPrefs | null>(null);
  const { run } = props;
  useEffect(() => { void run(() => window.lumen.appPrefs()).then((value) => value && setPrefs(value)); }, [run]);

  const change = async (patch: Partial<AppPrefs>) => {
    const next = await run(() => window.lumen.appPrefs(patch), "Saved.");
    if (next) setPrefs(next);
    if (patch.startOnBoot) props.onStartOnBoot();
  };

  if (!prefs) return null;
  return (
    <Section title="Startup and tray" note="These apply as soon as you change them.">
      <Check checked={prefs.startOnBoot} onChange={(v) => void change({ startOnBoot: v })} label="Start Lumen when I log in" hint="Opens quietly in the tray and starts hosting." />
      <Check checked={prefs.closeToTray} onChange={(v) => void change({ closeToTray: v })} label="Keep running in the tray when I close the window" />
      <Check checked={prefs.notifications} onChange={(v) => void change({ notifications: v })} label="Notify me when someone connects or disconnects" />
      {prefs.blankSupported && (
        <Check checked={prefs.blankScreen} onChange={(v) => void change({ blankScreen: v })} label="Blank this computer's screen while someone is connected" hint="People in the room see black; the viewer sees normally. It comes back when they disconnect." />
      )}
    </Section>
  );
}

type Visit = { id: string; name: string; how: string; started: number; ended: number | null };

function History(props: { run: Run }) {
  const [visits, setVisits] = useState<Visit[]>([]);

  useEffect(() => {
    const poll = () => api<Visit[]>("GET", "history").then(setVisits).catch(() => undefined);
    void poll();
    const id = window.setInterval(() => void poll(), 4000);
    return () => window.clearInterval(id);
  }, []);

  const length = (visit: Visit) => {
    if (visit.ended === null) return "still open";
    const minutes = Math.round((visit.ended - visit.started) / 60);
    return minutes < 1 ? "under a minute" : minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  };

  return (
    <>
      <h2>Connection history</h2>
      {visits.length === 0 ? <p className="muted">Nobody has connected yet.</p> : (
        <>
          <ul className="list history">
            {visits.map((visit) => (
              <li key={visit.id} className="list-row">
                <div className="grow">
                  <strong>{visit.name}</strong>
                  <span>{new Date(visit.started * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}, {length(visit)}. {visit.how}.</span>
                </div>
              </li>
            ))}
          </ul>
          <div className="actions invite">
            <button className="btn" onClick={async () => { if (await props.run(() => api("DELETE", "history"), "History cleared.")) setVisits([]); }}>Clear history</button>
          </div>
        </>
      )}
    </>
  );
}

type Update = Awaited<ReturnType<Window["lumen"]["updates"]>>;

function UpdateSection(props: { run: Run }) {
  const [update, setUpdate] = useState<Update | null>(null);

  useEffect(() => {
    const poll = () => window.lumen.updates().then(setUpdate).catch(() => undefined);
    void poll();
    const id = window.setInterval(() => void poll(), 1000);
    return () => window.clearInterval(id);
  }, []);

  if (!update) return null;
  const text = {
    idle: "", checking: "Checking…", latest: "You have the newest version.",
    downloading: `Downloading ${update.version ?? ""}: ${update.percent ?? 0}%`,
    ready: `Version ${update.version} is ready to install.`,
    error: "Could not check: " + (update.message ?? "unknown error"),
    manual: "This copy cannot update itself. Install the Setup .exe or .deb to get automatic updates."
  }[update.state];
  const act = async (action: "check" | "install") => {
    const next = await props.run(() => window.lumen.updates(action));
    if (next) setUpdate(next);
  };

  return (
    <Section title="Updates" note={"You are on version " + update.current + "."}>
      <p role="status">{text || "Lumen checks by itself every few hours."}</p>
      <div className="actions">
        {update.state === "ready" ? (
          <button type="button" className="btn btn-primary" onClick={() => void act("install")}>Restart to update</button>
        ) : update.state === "manual" ? (
          <button type="button" className="btn" onClick={() => void props.run(() => window.lumen.openExternal("https://github.com/Vortex7171/Lumen/releases/latest"))}>Open downloads</button>
        ) : (
          <button type="button" className="btn" disabled={update.state === "checking" || update.state === "downloading"} onClick={() => void act("check")}>Check for updates</button>
        )}
      </div>
    </Section>
  );
}

function Section(props: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="section">
      <div><h2>{props.title}</h2>{props.note && <p>{props.note}</p>}</div>
      <div className="section-body">{props.children}</div>
    </section>
  );
}

function Field(props: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field"><span>{props.label}</span>{props.children}{props.hint && <small>{props.hint}</small>}</label>;
}

function Check(props: { checked: boolean; onChange: (value: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="check">
      <input type="checkbox" checked={props.checked} onChange={(e) => props.onChange(e.target.checked)} />
      <span>{props.label}{props.hint && <small>{props.hint}</small>}</span>
    </label>
  );
}
