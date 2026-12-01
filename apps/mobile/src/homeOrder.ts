// Home order (v20): a live alert is the first thing on the home; closed and quiet threads move to
// "Earlier alerts" lower down. Order within each list is kept. Pure, so node --test checks it.
export function splitThreads<T extends { live: boolean }>(threads: T[]): { live: T[]; past: T[] } {
  return { live: threads.filter((t) => t.live), past: threads.filter((t) => !t.live) };
}
