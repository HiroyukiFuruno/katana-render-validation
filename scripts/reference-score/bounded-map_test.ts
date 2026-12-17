import { expect, test } from "bun:test";
import { boundedMap } from "./bounded-map";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

test("preserves input order and never exceeds concurrency", async () => {
  let active = 0;
  let peak = 0;
  const result = await boundedMap([1, 2, 3, 4], 2, async (value) => {
    active += 1;
    peak = Math.max(peak, active);
    await Promise.resolve();
    active -= 1;
    return value * 2;
  });
  expect(result).toEqual({ results: [2, 4, 6, 8], started: 4 });
  expect(peak).toBeLessThanOrEqual(2);
});

test("accepts empty input without invoking the worker", async () => {
  let calls = 0;
  const result = await boundedMap([], 2, async (value: never) => {
    calls += 1;
    return value;
  });
  expect(result).toEqual({ results: [], started: 0 });
  expect(calls).toBe(0);
});

test("rejects invalid concurrency", async () => {
  await expect(boundedMap([1], 0, async (value) => value)).rejects.toThrow(
    "concurrency must be a positive integer",
  );
  await expect(boundedMap([1], 1.5, async (value) => value)).rejects.toThrow(
    "concurrency must be a positive integer",
  );
});

test("stops scheduling after a result while awaiting started work", async () => {
  const gates = [deferred<number>(), deferred<number>()];
  const started: number[] = [];
  const promise = boundedMap(
    [1, 2, 3, 4],
    2,
    async (value) => {
      started.push(value);
      if (value <= 2) return gates[value - 1].promise;
      return value;
    },
    (value) => value === 1,
  );
  await Promise.resolve();
  expect(started).toEqual([1, 2]);
  gates[0].resolve(1);
  await Promise.resolve();
  expect(started).toEqual([1, 2]);
  gates[1].resolve(2);
  const result = await promise;
  expect(result).toEqual({ results: [1, 2, undefined, undefined], started: 2 });
});

test("waits for started workers before rethrowing an undefined error", async () => {
  const gate = deferred<void>();
  let finished = false;
  const promise = boundedMap([1, 2], 2, async (value) => {
    if (value === 1) {
      await gate.promise;
      finished = true;
      return value;
    }
    throw undefined;
  });
  await Promise.resolve();
  gate.resolve();
  await expect(promise).rejects.toBeUndefined();
  expect(finished).toBe(true);
});

test("a failing stop predicate prevents queued work and waits for active work", async () => {
  const gate = deferred<number>();
  const started: number[] = [];
  const failure = new Error("invalid result");
  const promise = boundedMap(
    [1, 2, 3],
    2,
    async (value) => {
      started.push(value);
      return value === 2 ? gate.promise : value;
    },
    (value) => {
      if (value === 1) throw failure;
      return false;
    },
  );
  await Promise.resolve();
  expect(started).toEqual([1, 2]);
  gate.resolve(2);
  await expect(promise).rejects.toBe(failure);
  expect(started).toEqual([1, 2]);
});

test("external cancellation stops new work while started work finishes", async () => {
  const gates = [deferred<number>(), deferred<number>()];
  let cancelled = false;
  const started: number[] = [];
  const promise = boundedMap(
    [1, 2, 3],
    2,
    async (value) => {
      started.push(value);
      return gates[value - 1].promise;
    },
    () => false,
    () => !cancelled,
  );
  cancelled = true;
  gates[0].resolve(1);
  gates[1].resolve(2);
  expect(await promise).toEqual({ results: [1, 2, undefined], started: 2 });
  expect(started).toEqual([1, 2]);
});
