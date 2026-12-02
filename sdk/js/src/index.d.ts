/** Types for `tokenheron`: the small recorder for writing the call yourself. */
export interface Recorder {
  /** Copies one finished call to the dashboard. Resolves true when it was sent; never rejects. */
  record(job: string, call: Record<string, any>): Promise<boolean>;
  [key: string]: any;
}
export function createRecorder(options?: Record<string, any>): Recorder;
export function buildPayload(job: string, call: Record<string, any>): Record<string, any>;
export function cleanFeature(value: unknown): string | undefined;
export const SHAPES: readonly string[];
export function legacyColumns(...args: any[]): any;
export function readOutput(...args: any[]): any;
export function readUsage(...args: any[]): any;
export { task } from "./auto.js";
