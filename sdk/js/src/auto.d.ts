/** Types for `tokenheron/auto`: zero-code recording for Node 18+. */
export interface AutoOptions {
  apiUrl?: string;
  apiKey?: string;
  sendText?: boolean;
  normalise?: string;
  fetch?: boolean;
  onError?: (error: unknown) => void;
  [key: string]: any;
}
/** Optional: tie the calls made inside fn to a task you already named. */
export function task<T>(name: string, fn: () => T | Promise<T>): Promise<T>;
export function instrument(options?: AutoOptions): Promise<void>;
export function wrap<T>(client: T, options?: AutoOptions): T;
export function wrapFetch<F extends (...args: any[]) => any>(fetchFn: F, options?: AutoOptions & { job?: string }): F;
export function restoreFetch(): void;
export function stop(): void;
export function flush(): Promise<void>;
