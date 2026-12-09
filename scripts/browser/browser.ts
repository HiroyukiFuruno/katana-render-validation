import os from "node:os";
import path from "node:path";
import type { PlaywrightModule } from "./browser-types";

export function expandHome(value: string) {
  return value.startsWith("~/") ? path.join(os.homedir(), value.slice(2)) : value;
}

export class PlaywrightLoader {
  async load(): Promise<PlaywrightModule> {
    return (await import("playwright")) as PlaywrightModule;
  }
}
