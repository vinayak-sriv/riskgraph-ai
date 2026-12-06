import { expect, it, vi } from "vitest";
import { abortableDelay, pollScanJob } from "./scan-job";

const response = (value: unknown, ok = true) =>
  ({ ok, status: ok ? 200 : 503, json: async () => value }) as Response;
const noWait = async () => {};

it("polls until a scan reaches a terminal state", async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce(response({ status: "RUNNING" }))
    .mockResolvedValueOnce(response({ status: "COMPLETED" }));

  const job = await pollScanJob(
    "job-1",
    { status: "QUEUED" },
    new AbortController().signal,
    request,
    noWait,
  );

  expect(job.status).toBe("COMPLETED");
  expect(request).toHaveBeenCalledTimes(2);
});

it("bounds polling even when a service never finishes", async () => {
  const request = vi.fn().mockResolvedValue(response({ status: "RUNNING" }));

  await expect(
    pollScanJob(
      "job-1",
      { status: "QUEUED" },
      new AbortController().signal,
      request,
      noWait,
      2,
    ),
  ).rejects.toThrow("polling limit exceeded");
  expect(request).toHaveBeenCalledTimes(2);
});

it("rejects immediately when polling has already been cancelled", async () => {
  const controller = new AbortController();
  controller.abort(new DOMException("Cancelled", "AbortError"));

  await expect(abortableDelay(1000, controller.signal)).rejects.toThrow(
    "Cancelled",
  );
});
