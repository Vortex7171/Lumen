// Blank this computer's own monitors during a session, while the viewer still sees the picture.
import { app, BrowserWindow, screen } from "electron";
import { execFile, execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

let covers: BrowserWindow[] = [];
let dimmed: string[] = [];
const marker = () => path.join(app.getPath("userData"), "screen-blanked");

export function blankSupported(): boolean {
  // Windows 10 2004 is the first that can show a window on the monitor but leave it out of capture.
  if (process.platform === "win32") return Number(os.release().split(".")[2]) >= 19041;
  return process.platform === "linux" && Boolean(process.env.DISPLAY) && process.env.XDG_SESSION_TYPE !== "wayland";
}

function outputs(): string[] {
  try {
    return execFileSync("xrandr", ["--query"], { encoding: "utf8", timeout: 4000 })
      .split("\n").filter((line) => / connected .*\d+x\d+\+/.test(line)).map((line) => line.split(" ")[0]);
  } catch {
    return [];
  }
}

export function setBlank(on: boolean): void {
  if (!blankSupported()) return;
  if (process.platform === "win32") {
    if (!on) {
      covers.forEach((cover) => cover.destroy());
      covers = [];
      return;
    }
    if (covers.length === screen.getAllDisplays().length) return;
    setBlank(false);
    covers = screen.getAllDisplays().map(({ bounds }) => {
      const cover = new BrowserWindow({
        ...bounds, show: false, frame: false, focusable: false, skipTaskbar: true, resizable: false,
        movable: false, enableLargerThanScreen: true, backgroundColor: "#000000"
      });
      cover.setContentProtection(true);
      cover.setIgnoreMouseEvents(true);
      cover.setAlwaysOnTop(true, "screen-saver");
      cover.setBounds(bounds);
      cover.showInactive();
      return cover;
    });
    return;
  }
  // X11: turning brightness down changes what the monitor shows, not what is captured.
  if (on) {
    dimmed = outputs();
    if (dimmed.length) fs.writeFileSync(marker(), dimmed.join("\n"));
    // Reapplied on every call because games and night light reset it.
    dimmed.forEach((output) => execFile("xrandr", ["--output", output, "--brightness", "0"], () => undefined));
  } else {
    restoreBrightness();
  }
}

// Also run at startup, in case Lumen was killed while the screen was dark.
export function restoreBrightness(): void {
  if (process.platform !== "linux" || !fs.existsSync(marker())) return;
  for (const output of fs.readFileSync(marker(), "utf8").split("\n").filter(Boolean)) {
    try {
      execFileSync("xrandr", ["--output", output, "--brightness", "1"], { timeout: 4000 });
    } catch {
      // The monitor has been unplugged.
    }
  }
  fs.rmSync(marker(), { force: true });
  dimmed = [];
}
