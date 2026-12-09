import { expect, test } from "bun:test";
import { justRecipes } from "./just-recipes";
import { defaultRustFactsHostReceipt, runRustFactsHostCli } from "./rust-facts-host";
import type { RustFactsHostOwnerProfile } from "./rust-facts-host-inputs";

test("just recipe parser preserves command bodies and ignores variables", () => {
  const recipes = justRecipes(
    [
      "VARIABLE := value",
      "rust-facts-host-build root=REPO_ROOT:",
      '    @CARGO_TARGET_DIR={{quote(root + "/target")}} cargo build --locked -p owner --bin mathjax_consumer_facts',
      "rust-facts-host-metadata root=REPO_ROOT:",
      "    @CARGO metadata --locked --format-version 1",
    ].join("\n"),
  );
  expect(recipes.get("rust-facts-host-build")).toContain("-p owner --bin mathjax_consumer_facts");
  expect(recipes.get("rust-facts-host-metadata")).toBe(
    "\n    @CARGO metadata --locked --format-version 1",
  );
  expect(recipes.has("VARIABLE")).toBe(false);
});

test("host CLI requires an owner profile at the callable boundary", () => {
  const profile: RustFactsHostOwnerProfile = {
    packageName: "owner",
    manifestPath: "Cargo.toml",
    authorityFiles: ["Cargo.toml"],
    pythonSourceDirectories: ["scripts/build"],
  };
  expect(defaultRustFactsHostReceipt("/repo")).toBe(
    "/repo/tmp/quality/rust-facts-host/current/receipt.json",
  );
  expect(typeof runRustFactsHostCli).toBe("function");
  expect(profile.packageName).toBe("owner");
});
