import { app, BrowserWindow, dialog, ipcMain, Menu, nativeImage, Notification, powerSaveBlocker, shell, Tray } from "electron";
import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import * as path from "node:path";
import * as fs from "node:fs";
import * as os from "node:os";
import { fileURLToPath } from "node:url";
import updater from "electron-updater";
import { blankSupported, restoreBrightness, setBlank } from "./blank";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const isDevelopment = !app.isPackaged;
const serviceName = process.platform === "win32" ? "Lumen-Service.exe" : "Lumen-Service";

let mainWindow: BrowserWindow | null = null;
let backend: ChildProcess | null = null;
let backendPort = 0;
let backendToken = "";
let backendReady: Promise<void> | null = null;

type AppPrefs = { startOnBoot: boolean; closeToTray: boolean; notifications: boolean; blankScreen: boolean };
type HostState = { running: boolean; viewers: number };

let tray: Tray | null = null;
let quitting = false;
let viewers = 0;
let sleepBlocker: number | null = null;
const startHidden = process.argv.includes("--hidden");

const prefsPath = () => path.join(app.getPath("userData"), "app-prefs.json");

function readPrefs(): AppPrefs {
  const defaults: AppPrefs = { startOnBoot: false, closeToTray: true, notifications: true, blankScreen: false };
  try {
    return { ...defaults, ...JSON.parse(fs.readFileSync(prefsPath(), "utf8")) };
  } catch {
    return defaults;
  }
}

// Electron has no login-item support on Linux, so write the XDG autostart entry ourselves.
function applyStartOnBoot(enabled: boolean): void {
  if (process.platform !== "linux") {
    app.setLoginItemSettings({ openAtLogin: enabled, args: ["--hidden"] });
    return;
  }
  const directory = path.join(process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config"), "autostart");
  const entry = path.join(directory, "lumen.desktop");
  if (!enabled) {
    fs.rmSync(entry, { force: true });
    return;
  }
  const command = isDevelopment ? `"${process.execPath}" "${app.getAppPath()}"` : `"${process.execPath}"`;
  fs.mkdirSync(directory, { recursive: true });
  fs.writeFileSync(entry, `[Desktop Entry]\nType=Application\nName=Lumen\nExec=${command} --hidden\nTerminal=false\nX-GNOME-Autostart-enabled=true\n`);
}

function writePrefs(patch: Partial<AppPrefs>): AppPrefs {
  const next = { ...readPrefs() };
  for (const key of ["startOnBoot", "closeToTray", "notifications", "blankScreen"] as const) {
    if (typeof patch[key] === "boolean") next[key] = patch[key];
  }
  if (typeof patch.startOnBoot === "boolean") applyStartOnBoot(next.startOnBoot);
  fs.writeFileSync(prefsPath(), JSON.stringify(next));
  return next;
}

function showWindow(): void {
  if (!mainWindow) createWindow();
  if (mainWindow?.isMinimized()) mainWindow.restore();
  mainWindow?.show();
  mainWindow?.focus();
}

function notify(body: string): void {
  if (readPrefs().notifications && Notification.isSupported()) new Notification({ title: "Lumen", body }).show();
}

async function setHosting(running: boolean): Promise<void> {
  try {
    await requestBackend("POST", "/api/desktop/host/" + (running ? "start" : "stop"));
    await watchHost();
  } catch (error) {
    dialog.showErrorBox("Lumen", error instanceof Error ? error.message : String(error));
  }
}

function updateTray(state: HostState): void {
  if (!tray) return;
  const status = !state.running ? "Hosting is off" : state.viewers ? "Someone is connected" : "Ready for connections";
  tray.setToolTip("Lumen: " + status);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: status, enabled: false },
    { type: "separator" },
    { label: "Open Lumen", click: showWindow },
    { label: state.running ? "Stop hosting" : "Start hosting", click: () => void setHosting(!state.running) },
    { type: "separator" },
    ...(updateReady ? [{ label: `Restart to update to ${updateReady}`, click: installUpdate }] : []),
    { label: "Quit Lumen", click: () => app.quit() }
  ]));
}

let lastState = "";
let updateReady = "";

type UpdateState = {
  state: "idle" | "checking" | "latest" | "downloading" | "ready" | "error" | "manual";
  current: string; version?: string; percent?: number; message?: string;
};

let update: UpdateState = { state: "idle", current: app.getVersion() };

const setUpdate = (next: Omit<UpdateState, "current">) => { update = { ...next, current: app.getVersion() }; };

// Only installed builds can replace themselves; the zip and tar.gz downloads cannot.
function canSelfUpdate(): boolean {
  if (isDevelopment) return false;
  if (process.platform === "win32") return fs.existsSync(path.join(path.dirname(process.execPath), "Uninstall Lumen.exe"));
  return process.platform === "linux" && fs.existsSync(path.join(process.resourcesPath, "package-type"));
}

function checkForUpdates(): void {
  if (!canSelfUpdate()) {
    setUpdate({ state: "manual" });
    return;
  }
  if (update.state === "checking" || update.state === "downloading" || update.state === "ready") return;
  setUpdate({ state: "checking" });
  void updater.autoUpdater.checkForUpdates().catch(() => undefined);
}

function startUpdates(): void {
  if (!canSelfUpdate()) {
    setUpdate({ state: "manual" });
    return;
  }
  const { autoUpdater } = updater;
  // The Linux package asks for a password, so there it only installs when the user chooses to.
  autoUpdater.autoInstallOnAppQuit = process.platform === "win32";
  autoUpdater.on("error", (error) => setUpdate({ state: "error", message: error.message.split("\n")[0].slice(0, 200) }));
  autoUpdater.on("update-not-available", () => setUpdate({ state: "latest" }));
  autoUpdater.on("update-available", (info) => setUpdate({ state: "downloading", version: info.version, percent: 0 }));
  autoUpdater.on("download-progress", (progress) => setUpdate({ state: "downloading", version: update.version, percent: Math.round(progress.percent) }));
  autoUpdater.on("update-downloaded", (info) => {
    updateReady = info.version;
    setUpdate({ state: "ready", version: info.version });
    notify(`Lumen ${info.version} is ready. Restart from Settings or the tray icon to update.`);
    lastState = "";
    void watchHost();
  });
  checkForUpdates();
  setInterval(checkForUpdates, 6 * 60 * 60 * 1000);
}

function installUpdate(): void {
  quitting = true;
  updater.autoUpdater.quitAndInstall();
}

// Keeps the tray current, announces viewers, and stops the computer sleeping mid-session.
async function watchHost(): Promise<void> {
  let state: HostState;
  try {
    const result = await requestBackend("GET", "/api/desktop/host") as HostState;
    state = { running: Boolean(result.running), viewers: Number(result.viewers) || 0 };
  } catch {
    setBlank(false); // never leave the screen dark if the service has gone
    return;
  }
  setBlank(state.viewers > 0 && readPrefs().blankScreen);
  if (state.viewers > viewers) notify("Someone connected to this computer.");
  if (state.viewers < viewers) notify("The viewer disconnected.");
  viewers = state.viewers;
  if (viewers && sleepBlocker === null) sleepBlocker = powerSaveBlocker.start("prevent-display-sleep");
  if (!viewers && sleepBlocker !== null) {
    powerSaveBlocker.stop(sleepBlocker);
    sleepBlocker = null;
  }
  // Rebuilding an unchanged menu would close it while the user is reading it.
  const key = JSON.stringify(state);
  if (key !== lastState) {
    lastState = key;
    updateTray(state);
  }
}

function createTray(): void {
  const folder = isDevelopment ? path.join(projectRoot(), "lumen", "static") : path.join(process.resourcesPath, "viewer");
  try {
    const icon = nativeImage.createFromPath(path.join(folder, "lumen-32.png"));
    tray = new Tray(process.platform === "darwin" ? icon.resize({ width: 18, height: 18 }) : icon);
    tray.on("click", showWindow);
    updateTray({ running: false, viewers: 0 });
  } catch (error) {
    console.warn("No system tray available:", error);
  }
}

type DeviceInput = { name: string; address?: string; host_id?: string; relay?: string; code?: string };

function projectRoot(): string {
  return isDevelopment ? path.resolve(app.getAppPath(), "..") : app.getPath("userData");
}

function backendCommand(): { command: string; args: string[]; cwd: string } {
  if (isDevelopment) {
    return {
      command: process.env.LUMEN_PYTHON || (process.platform === "win32" ? "python" : "python3"),
      args: ["-m", "lumen.desktop_service"],
      cwd: projectRoot()
    };
  }
  return {
    command: path.join(process.resourcesPath, "backend", serviceName),
    args: [],
    cwd: app.getPath("userData")
  };
}

function startBackend(): Promise<void> {
  if (backendReady) return backendReady;
  backendReady = new Promise((resolve, reject) => {
    backendToken = randomBytes(32).toString("base64url");
    const command = backendCommand();
    backend = spawn(command.command, command.args, {
      cwd: command.cwd,
      windowsHide: true,
      // The service exits when this pipe closes, so it can never outlive the app.
      stdio: ["pipe", "pipe", "pipe"],
      env: {
        ...process.env,
        LUMEN_DESKTOP_TOKEN: backendToken,
        LUMEN_EXIT_WITH_PARENT: "1",
        PYTHONPATH: isDevelopment ? projectRoot() : process.env.PYTHONPATH || ""
      }
    });

    let stdoutBuffer = "";
    let settled = false;
    const timeout = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error("The Lumen background service did not start in time."));
        backend?.kill();
      }
    }, 20_000);

    backend.stdout?.on("data", (chunk: Buffer) => {
      stdoutBuffer += chunk.toString("utf8");
      const lines = stdoutBuffer.split(/\r?\n/);
      stdoutBuffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.startsWith("LUMEN_DESKTOP_READY:")) {
          if (line.trim()) console.info("[Lumen service] " + line);
          continue;
        }
        try {
          const message = JSON.parse(line.slice("LUMEN_DESKTOP_READY:".length)) as { port: number };
          if (!Number.isInteger(message.port) || message.port < 1 || message.port > 65535) {
            throw new Error("The background service returned an invalid port.");
          }
          backendPort = message.port;
          settled = true;
          clearTimeout(timeout);
          resolve();
        } catch (error) {
          settled = true;
          clearTimeout(timeout);
          reject(error);
        }
      }
    });

    backend.stderr?.on("data", (chunk: Buffer) => {
      const message = chunk.toString("utf8").trim();
      if (message) console.warn("[Lumen service] " + message);
    });

    backend.once("error", (error) => {
      if (!settled) {
        settled = true;
        clearTimeout(timeout);
        reject(error);
      }
    });

    backend.once("exit", (code) => {
      backendPort = 0;
      if (!settled) {
        settled = true;
        clearTimeout(timeout);
        reject(new Error("The Lumen background service exited during startup (" + (code ?? "unknown") + ")."));
      }
    });
  });
  return backendReady;
}

async function requestBackend(method: string, endpoint: string, body?: unknown): Promise<unknown> {
  const allowedMethods = new Set(["GET", "POST", "PUT", "DELETE"]);
  if (!allowedMethods.has(method)) throw new Error("Unsupported desktop-service request.");
  if (!endpoint.startsWith("/api/desktop/") || endpoint.includes("..")) {
    throw new Error("Unsupported desktop-service endpoint.");
  }
  if (!backendPort) await startBackend();

  const response = await fetch("http://127.0.0.1:" + backendPort + endpoint, {
    method,
    headers: { "content-type": "application/json", "x-lumen-token": backendToken },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(15_000)
  });
  const result = await response.json().catch(() => ({})) as { detail?: string };
  if (!response.ok) throw new Error(result.detail || ("The Lumen service returned HTTP " + response.status + "."));
  return result;
}

function webAddress(value: unknown): string {
  const text = String(value || "").trim();
  if (!text) return "";
  const url = new URL(text);
  if (!["http:", "https:", "ws:", "wss:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("Addresses must start with http:// or https://.");
  }
  return text;
}

// The viewer ships with the app, so it never depends on the version a relay happens to run.
async function openSession(device: DeviceInput): Promise<void> {
  const lan = webAddress(device.address);
  const relay = lan ? "" : webAddress(device.relay);
  if (!lan && !relay) throw new Error("No relay is set. Choose one in Settings, or add a LAN address.");

  const viewer = isDevelopment
    ? path.join(projectRoot(), "lumen", "static", "index.html")
    : path.join(process.resourcesPath, "viewer", "index.html");
  const session = new BrowserWindow({
    width: 1440, height: 900, minWidth: 720, minHeight: 480,
    backgroundColor: "#03060D",
    title: "Lumen · " + (device.name || "Remote session"),
    autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true }
  });
  session.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  session.webContents.on("will-navigate", (event) => event.preventDefault());
  await session.loadFile(viewer, {
    query: {
      name: String(device.name || ""),
      host_id: String(device.host_id || ""),
      lan,
      relay,
      code: String(device.code || "")
    }
  });
}

let hintShown = false;

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1180, height: 780, minWidth: 900, minHeight: 620,
    show: false, backgroundColor: "#03060D", title: "Lumen",
    autoHideMenuBar: true,
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    webPreferences: {
      preload: path.join(__dirname, "../preload/index.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWindow.once("ready-to-show", () => { if (!startHidden || !tray) mainWindow?.show(); });
  mainWindow.on("close", (event) => {
    if (quitting || !tray || !readPrefs().closeToTray) return;
    event.preventDefault();
    mainWindow?.hide();
    if (!hintShown) notify("Still running in the system tray. Quit from the tray icon.");
    hintShown = true;
  });
  mainWindow.on("closed", () => { mainWindow = null; });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) void shell.openExternal(url);
    return { action: "deny" };
  });

  const devUrl = process.env.ELECTRON_RENDERER_URL || process.env.VITE_DEV_SERVER_URL;
  if (devUrl) {
    void mainWindow.loadURL(devUrl);
    mainWindow.webContents.openDevTools({ mode: "detach" });
  } else {
    void mainWindow.loadFile(path.join(__dirname, "../renderer/index.html"));
  }
}

ipcMain.handle("lumen:api", async (_event, input: { method: string; endpoint: string; body?: unknown }) => {
  if (!input || typeof input.method !== "string" || typeof input.endpoint !== "string") {
    throw new Error("Invalid desktop-service request.");
  }
  return requestBackend(input.method, input.endpoint, input.body);
});

ipcMain.handle("lumen:open-session", async (_event, device: DeviceInput) => {
  if (!device || typeof device.name !== "string" || typeof (device.address ?? "") !== "string") {
    throw new Error("Invalid computer details.");
  }
  await openSession(device);
  return { opened: true };
});

ipcMain.handle("lumen:open-external", async (_event, address: string) => {
  const url = new URL(address);
  if (url.protocol !== "https:") throw new Error("Only HTTPS links can be opened externally.");
  await shell.openExternal(url.toString());
  return { opened: true };
});

ipcMain.handle("lumen:app-prefs", (_event, patch?: Partial<AppPrefs>) => {
  const prefs = patch ? writePrefs(patch) : readPrefs();
  if (patch) void watchHost();
  return { ...prefs, blankSupported: blankSupported() };
});

ipcMain.handle("lumen:updates", (_event, action?: string) => {
  if (action === "check") checkForUpdates();
  if (action === "install" && updateReady) installUpdate();
  return update;
});

Menu.setApplicationMenu(null);

// Chromium swaps local addresses (IPv6 included) for .local names, which the other computer often
// cannot resolve, so it has nothing to punch towards. Sessions are paired, so send the real ones.
app.commandLine.appendSwitch("disable-features", "WebRtcHideLocalIpsWithMdns");

// A second launch just brings the running copy forward.
const primary = app.requestSingleInstanceLock();
if (!primary) app.quit();
app.on("second-instance", showWindow);

app.whenReady().then(async () => {
  if (!primary) return;
  app.setAppUserModelId("app.lumen.desktop");
  restoreBrightness();
  try {
    await startBackend();
    createTray();
    createWindow();
    // Refresh the autostart entry in case the app folder moved since it was written.
    if (readPrefs().startOnBoot) applyStartOnBoot(true);
    setInterval(() => void watchHost(), 3000);
    void watchHost();
    startUpdates();
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    console.error("Lumen startup failed:", error);
    dialog.showErrorBox(
      "Lumen could not start",
      "The local desktop service did not start.\n\n" + detail +
        "\n\nPlease install the latest Lumen build for your platform. If the problem continues, include this message when reporting it."
    );
    app.quit();
  }
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
app.on("before-quit", () => {
  quitting = true;
  setBlank(false);
  backend?.stdin?.end();
  backend?.kill();
  backend = null;
  backendPort = 0;
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
