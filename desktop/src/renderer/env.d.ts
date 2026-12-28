/// <reference types="vite/client" />

import type { LumenApi } from "../preload";

declare global {
  const __APP_VERSION__: string;

  interface Window {
    lumen: LumenApi;
  }
}

export {};
