import { app, BrowserWindow, dialog, ipcMain, Menu, shell } from "electron";
import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const isDevelopment = !app.isPackaged;
const serviceName = process.platform === "win32" ? "Lumen-Service.exe" : "Lumen-Service";

let mainWindow: BrowserWindow | null = null;
let backend: ChildProcess | null = null;
let backendPort = 0;
let backendToken = "";
let backendReady: Promise<void> | null = null;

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
      stdio: ["ignore", "pipe", "pipe"],
      env: {
        ...process.env,
        LUMEN_DESKTOP_TOKEN: backendToken,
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

  mainWindow.once("ready-to-show", () => mainWindow?.show());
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

Menu.setApplicationMenu(null);

app.whenReady().then(async () => {
  app.setAppUserModelId("app.lumen.desktop");
  try {
    await startBackend();
    createWindow();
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
  backend?.kill();
  backend = null;
  backendPort = 0;
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
