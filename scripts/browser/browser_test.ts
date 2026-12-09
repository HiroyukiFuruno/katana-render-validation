import { expect, test } from "bun:test";
import { PlaywrightLoader, expandHome } from "./browser";

test("expandHome preserves non-home paths and expands a home path", () => {
  expect(expandHome("/tmp/example")).toBe("/tmp/example");
  expect(expandHome("~/example")).not.toBe("~/example");
});

test("PlaywrightLoader loads the installed browser module", async () => {
  const playwright = await new PlaywrightLoader().load();
  expect(playwright.chromium).toBeDefined();
  expect(typeof playwright.chromium.launch).toBe("function");
});
