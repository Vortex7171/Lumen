import { app, BrowserWindow, ipcMain, shell } from "electron";
import { randomBytes } from "node:crypto";
import { spawn, ChildProcess } from "node:child_process";
import path from "node:path";
import fs from "node:fs";

const bridgeUrl = "http://127.0.0.1:47822";
const bridgeToken = randomBytes(48).toString("hex");
let backend: ChildProcess | null = null;
let mainWindow: BrowserWindow | null = null;
let stopping = false;

function backendExecutable(): { command: string; args: string[]; cwd: string } {
  if (app.isPackaged) {
    const executable = process.platform === "win32" ? "lumen-backend.exe" : "lumen-backend";
    const directory = path.join(process.resourcesPath, "lumen-backend");
    const binary = path.join(directory, executable);
    if (!fs.existsSync(binary)) throw new Error("The Lumen backend runtime is missing from this installation.");
    return { command: binary, args: [], cwd: directory };
  }
  const repositoryRoot = path.resolve(__dirname, "../..");
  const entry = path.join(repositoryRoot, "run_electron_backend.py");
  const python = process.env.LUMEN_PYTHON || (process.platform === "win32" ? "python" : "python3");
  return { command: python, args: [entry], cwd: repositoryRoot };
}

function startBackend(): void {
  const executable = backendExecutable();
  backend = spawn(executable.command, executable.args, {
    cwd: executable.cwd,
    env: {
      ...process.env,
      LUMEN_BRIDGE_TOKEN: bridgeToken,
      LUMEN_BRIDGE_HOST: "127.0.0.1",
      LUMEN_BRIDGE_PORT: "47822",
      LUMEN_NO_BROWSER: "1",
      PYTHONUNBUFFERED: "1"
    },
    windowsHide: true,
    stdio: "ignore"
  });
  backend.on("error", (error) => console.error("Lumen backend failed to launch:", error));
  backend.on("exit", (code) => {
    backend = null;
    if (!stopping && code !== 0) console.error("Lumen backend exited unexpectedly:", code);
  });
}

async function waitForBackend(): Promise<void> {
  const deadline = Date.now() + 15000;
  let lastError = "The local control service did not start.";
  while (Date.now() < deadline) {
    try {
      const response = await fetch(bridgeUrl + "/api/v1/health", {
        headers: { Authorization: "Bearer " + bridgeToken },
        signal: AbortSignal.timeout(1000)
      });
      if (response.ok) return;
      lastError = "The local control service returned " + response.status + ".";
    } catch (error) {
      lastError = error instanceof Error ? error.message : lastError;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(lastError);
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1440, height: 940, minWidth: 1080, minHeight: 700,
    show: false, title: "Lumen", backgroundColor: "#090c12", autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true
    }
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) void shell.openExternal(url);
    return { action: "deny" };
  });
  if (process.env.VITE_DEV_SERVER_URL) {
    void mainWindow.loadURL(process.env.VITE_DEV_SERVER_URL);
    mainWindow.webContents.openDevTools({ mode: "detach" });
  } else {
    void mainWindow.loadFile(path.join(__dirname, "../dist/index.html"));
  }
  mainWindow.once("ready-to-show", () => mainWindow?.show());
  mainWindow.on("closed", () => { mainWindow = null; });
}

ipcMain.handle("lumen:request", async (_event, request: { path: string; method?: string; body?: unknown }) => {
  if (!request || typeof request.path !== "string" ||
      !request.path.startsWith("/api/v1/") || request.path.includes("..")) {
    throw new Error("Invalid local backend route.");
  }
  const method = String(request.method || "GET").toUpperCase();
  if (!["GET", "POST", "PUT", "DELETE"].includes(method)) throw new Error("Unsupported backend request method.");
  const response = await fetch(bridgeUrl + request.path, {
    method,
    headers: {
      Authorization: "Bearer " + bridgeToken,
      ...(request.body === undefined ? {} : { "Content-Type": "application/json" })
    },
    body: request.body === undefined ? undefined : JSON.stringify(request.body),
    signal: AbortSignal.timeout(15000)
  });
  const data = await response.json().catch((): Record<string, unknown> => ({})) as Record<string, unknown>;
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Lumen backend error (" + response.status + ").");
  }
  return data;
});

app.whenReady().then(async () => {
  try {
    startBackend();
    await waitForBackend();
    createWindow();
  } catch (error) {
    console.error(error);
    app.quit();
  }
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("before-quit", () => {
  stopping = true;
  if (backend && !backend.killed) backend.kill();
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});