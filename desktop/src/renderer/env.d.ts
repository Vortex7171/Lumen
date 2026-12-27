/// <reference types="vite/client" />

import type { LumenApi } from "../preload";

declare global {
  interface Window {
    lumen: LumenApi;
  }
}

export {};
