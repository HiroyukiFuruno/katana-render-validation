export interface BoundedMapResult<R> {
  results: Array<R | undefined>;
  started: number;
}

export async function boundedMap<T, R>(
  items: readonly T[],
  concurrency: number,
  run: (item: T, index: number) => Promise<R>,
  shouldStop: (result: R) => boolean = () => false,
  shouldStart: () => boolean = () => true,
): Promise<BoundedMapResult<R>> {
  if (!Number.isInteger(concurrency) || concurrency < 1) {
    throw new Error("concurrency must be a positive integer");
  }
  if (items.length === 0) return { results: [], started: 0 };

  const results: Array<R | undefined> = Array.from({ length: items.length });
  let nextIndex = 0;
  let started = 0;
  let stopped = false;
  let hasError = false;
  let firstError: unknown;
  const recordError = (error: unknown): void => {
    if (!hasError) firstError = error;
    hasError = true;
    stopped = true;
  };
  const mayStart = (): boolean => {
    if (stopped || nextIndex >= items.length) return false;
    try {
      if (shouldStart()) return true;
      stopped = true;
    } catch (error) {
      recordError(error);
    }
    return false;
  };

  const worker = async (): Promise<void> => {
    while (mayStart()) {
      const index = nextIndex;
      nextIndex += 1;
      started += 1;
      try {
        const result = await run(items[index] as T, index);
        results[index] = result;
        if (shouldStop(result)) stopped = true;
      } catch (error) {
        recordError(error);
      }
    }
  };

  await Promise.all(Array.from({ length: Math.min(concurrency, items.length) }, () => worker()));
  if (hasError) throw firstError;
  return { results, started };
}
