import { contextBridge, ipcRenderer } from "electron";

type RequestMethod = "GET" | "POST" | "PUT" | "DELETE";

type DeviceInput = {
  name: string;
  address?: string;
  host_id?: string;
  relay?: string;
  code?: string;
};

const lumenApi = {
  api<T = unknown>(method: RequestMethod, endpoint: string, body?: unknown): Promise<T> {
    return ipcRenderer.invoke("lumen:api", { method, endpoint, body }) as Promise<T>;
  },
  openSession(device: DeviceInput): Promise<{ opened: boolean }> {
    return ipcRenderer.invoke("lumen:open-session", device) as Promise<{ opened: boolean }>;
  },
  appPrefs(patch?: Partial<{ startOnBoot: boolean; closeToTray: boolean; notifications: boolean; blankScreen: boolean }>) {
    return ipcRenderer.invoke("lumen:app-prefs", patch) as Promise<{ startOnBoot: boolean; closeToTray: boolean; notifications: boolean; blankScreen: boolean; blankSupported: boolean }>;
  },
  updates(action?: "check" | "install") {
    return ipcRenderer.invoke("lumen:updates", action) as Promise<{
      state: "idle" | "checking" | "latest" | "downloading" | "ready" | "error" | "manual";
      current: string; version?: string; percent?: number; message?: string;
    }>;
  },
  openExternal(address: string): Promise<{ opened: boolean }> {
    return ipcRenderer.invoke("lumen:open-external", address) as Promise<{ opened: boolean }>;
  }
};

contextBridge.exposeInMainWorld("lumen", lumenApi);

export type LumenApi = typeof lumenApi;
