import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, externalizeDepsPlugin } from "electron-vite";
import react from "@vitejs/plugin-react";

const __dirname = dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin()],
    build: {
      lib: { formats: ["cjs"] }
    }
  },
  preload: {
    plugins: [externalizeDepsPlugin()],
    build: {
      lib: { formats: ["cjs"] }
    }
  },
  renderer: {
    define: { __APP_VERSION__: JSON.stringify(process.env.npm_package_version ?? "") },
    root: resolve(__dirname, "src/renderer"),
    server: {
      fs: { allow: [resolve(__dirname, "..")] }
    },
    plugins: [react()]
  }
});
