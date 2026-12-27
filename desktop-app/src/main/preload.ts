import { contextBridge, ipcRenderer } from "electron";
type BackendRequest = { path: string; method?: "GET" | "POST" | "PUT" | "DELETE"; body?: unknown };
contextBridge.exposeInMainWorld("lumen", {
  request: (request: BackendRequest) => ipcRenderer.invoke("lumen:request", request)
});