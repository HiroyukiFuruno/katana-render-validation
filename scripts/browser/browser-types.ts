import type { JsonInput } from "./json-types";

export interface BrowserLauncher {
  launch(options: { headless: boolean }): Promise<BrowserHandle>;
  executablePath?(): string;
}

export interface PlaywrightModule {
  chromium: BrowserLauncher;
}

export interface BrowserIdentityCDPSession {
  send(method: "SystemInfo.getProcessInfo"): Promise<JsonInput>;
  detach(): Promise<void>;
}

export interface BrowserHandle {
  newBrowserCDPSession?(): Promise<BrowserIdentityCDPSession>;
  version?(): string;
  newPage(options: {
    viewport: { width: number; height: number };
    deviceScaleFactor: number;
  }): Promise<PageHandle>;
  close(): Promise<void>;
}

export interface PageHandle {
  setContent(html: string, options: { waitUntil: "load" }): Promise<void>;
  setViewportSize?(viewport: { width: number; height: number }): Promise<void>;
  addScriptTag(options: { path: string }): Promise<undefined | object>;
  evaluate<Result>(callback: () => Result | Promise<Result>): Promise<Result>;
  evaluate<Result, Argument>(
    callback: (argument: Argument) => Result | Promise<Result>,
    argument: Argument,
  ): Promise<Result>;
  locator(selector: string): LocatorHandle;
  close(): Promise<void>;
}

export interface LocatorHandle {
  screenshot(options: { path: string; omitBackground: boolean }): Promise<Buffer>;
}

export interface FontReadyDocument extends Document {
  fonts: FontFaceSet;
}
