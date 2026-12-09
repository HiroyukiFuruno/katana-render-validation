import { expect, test } from "bun:test";
import fs from "node:fs";
import { owned } from "./owned-process";
import { createOwnedLifecycleFixture } from "./owned-process-test-fixture";

test("owned accepts the synthetic lifecycle proof", () => {
  const fixture = createOwnedLifecycleFixture();
  try {
    expect(() => owned(fixture.owner, fixture.lifecyclePin, "build")).not.toThrow();
  } finally {
    fs.rmSync(fixture.root, { recursive: true, force: true });
  }
});

test("owned rejects PID mutation", () => {
  const fixture = createOwnedLifecycleFixture();
  try {
    expect(() =>
      owned({ ...fixture.owner, pid: 124 }, fixture.lifecyclePin, "build"),
    ).toThrow(/lifecycle binding/);
  } finally {
    fs.rmSync(fixture.root, { recursive: true, force: true });
  }
});

test("owned rejects stdout mutation after a successful proof", () => {
  const fixture = createOwnedLifecycleFixture();
  try {
    expect(() => owned(fixture.owner, fixture.lifecyclePin, "build")).not.toThrow();
    fs.appendFileSync(fixture.owner.stdout.path, "tampered");
    expect(() => owned(fixture.owner, fixture.lifecyclePin, "build")).toThrow();
  } finally {
    fs.rmSync(fixture.root, { recursive: true, force: true });
  }
});
