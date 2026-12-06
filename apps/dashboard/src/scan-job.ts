import { api } from "./api";

export type ScanJob = {
  status?: string;
  reason_code?: string;
  code?: string;
};

type Request = typeof api;
type Wait = (milliseconds: number, signal: AbortSignal) => Promise<void>;

export const MAX_SCAN_POLLS = 64;

export function abortableDelay(milliseconds: number, signal: AbortSignal) {
  if (signal.aborted) {
    return Promise.reject(
      signal.reason ?? new DOMException("Request aborted", "AbortError"),
    );
  }
  return new Promise<void>((resolve, reject) => {
    const timeout = window.setTimeout(() => {
      signal.removeEventListener("abort", aborted);
      resolve();
    }, milliseconds);
    const aborted = () => {
      window.clearTimeout(timeout);
      reject(
        signal.reason ?? new DOMException("Request aborted", "AbortError"),
      );
    };
    signal.addEventListener("abort", aborted, { once: true });
  });
}

export async function pollScanJob(
  jobId: string,
  initial: ScanJob,
  signal: AbortSignal,
  request: Request = api,
  wait: Wait = abortableDelay,
  maxPolls = MAX_SCAN_POLLS,
): Promise<ScanJob> {
  let job = initial;
  let delay = 250;
  let polls = 0;
  while (job.status === "QUEUED" || job.status === "RUNNING") {
    if (polls++ >= maxPolls) throw new Error("Scan job polling limit exceeded");
    await wait(delay, signal);
    delay = Math.min(2000, delay * 2);
    const response = await request(`/scan-jobs/${jobId}`, { signal });
    job = (await response.json()) as ScanJob;
    if (!response.ok) throw new Error(job.code ?? `HTTP ${response.status}`);
  }
  return job;
}
