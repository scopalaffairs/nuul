/**
 * FileUploadModal's _upload() flow, since Task 9: uses tus-js-client for
 * chunked, resumable uploads instead of a single fetch() to
 * /api/bulk-import/upload. tus-js-client is mocked entirely — no real
 * network calls, no real tusd.
 *
 * Files are added through `_addFiles()` (not by setting `pendingFiles`
 * directly) because `#fumUpload` starts `disabled` in the initial render;
 * only `_addFiles()` -> `_syncUploadBtn()` clears that, and a disabled
 * button never fires a click in jsdom (matching real browsers).
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { FileUploadModal } from "./file-upload-modal.js";
import toast from "../utils/toast.js";

vi.mock("../utils/toast.js", () => {
  const loadingHandle = { update: vi.fn(), remove: vi.fn() };
  return {
    default: {
      loading: vi.fn(() => loadingHandle),
      success: vi.fn(),
      error: vi.fn(),
      warning: vi.fn(),
      info: vi.fn(),
      __loadingHandle: loadingHandle,
    },
  };
});

vi.mock("tus-js-client", () => {
  const startMock = vi.fn();
  return {
    // `function`, not an arrow: the component calls `new tus.Upload(...)`, and since
    // vitest 4 a mock invoked with `new` needs a constructible implementation.
    Upload: vi.fn().mockImplementation(function (file, opts) {
      return {
        start: startMock,
        options: opts,
        url: "http://localhost:1080/api/uploads/tus/abc123",
      };
    }),
    __startMock: startMock,
  };
});

function openModalWithFile(file) {
  const modal = new FileUploadModal();
  modal.open();
  modal._addFiles([file]);
  return modal;
}

describe("FileUploadModal upload flow", () => {
  it("uses tus.Upload instead of fetch for the upload call", async () => {
    const tus = await import("tus-js-client");
    const modal = openModalWithFile(
      new File(["content"], "test.md", { type: "text/markdown" })
    );

    modal.modal.querySelector("#fumUpload").click();
    await new Promise((r) => setTimeout(r, 0));

    expect(tus.Upload).toHaveBeenCalled();
    const [file, opts] = tus.Upload.mock.calls[0];
    expect(file.name).toBe("test.md");
    expect(opts.metadata.upload_type).toBe("bulk_import");
  });

  it("posts .json exports as chatgpt_production, not bulk_import", async () => {
    const tus = await import("tus-js-client");
    tus.Upload.mockClear();

    const modal = openModalWithFile(
      new File(["{}"], "conversations.json", { type: "application/json" })
    );

    modal.modal.querySelector("#fumUpload").click();
    await new Promise((r) => setTimeout(r, 0));

    const [, opts] = tus.Upload.mock.calls[0];
    expect(opts.metadata.upload_type).toBe("chatgpt_production");
  });

  it("points tus.Upload at AppConfig.api.tusBaseUrl", async () => {
    const { AppConfig } = await import("../config/app-config.js");
    const tus = await import("tus-js-client");
    tus.Upload.mockClear();

    const modal = openModalWithFile(
      new File(["content"], "test.md", { type: "text/markdown" })
    );

    modal.modal.querySelector("#fumUpload").click();
    await new Promise((r) => setTimeout(r, 0));

    const [, opts] = tus.Upload.mock.calls[0];
    expect(opts.endpoint).toBe(AppConfig.api.tusBaseUrl);
  });

  it("passes the checked auto_tag/cluster checkboxes through as metadata strings", async () => {
    const tus = await import("tus-js-client");
    tus.Upload.mockClear();

    const modal = openModalWithFile(
      new File(["content"], "test.md", { type: "text/markdown" })
    );
    modal.modal.querySelector("#fumAutoTag").checked = false;
    modal.modal.querySelector("#fumCluster").checked = true;

    modal.modal.querySelector("#fumUpload").click();
    await new Promise((r) => setTimeout(r, 0));

    const [, opts] = tus.Upload.mock.calls[0];
    expect(opts.metadata.auto_tag).toBe("false");
    expect(opts.metadata.cluster).toBe("true");
  });

  it("derives jobId from the tus upload URL's last path segment", async () => {
    const tus = await import("tus-js-client");
    tus.Upload.mockClear();

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: "completed", progress: { processed: 1, total: 1 } }),
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.useFakeTimers();

    try {
      const modal = openModalWithFile(
        new File(["content"], "test.md", { type: "text/markdown" })
      );
      modal.modal.querySelector("#fumUpload").click();
      await vi.advanceTimersByTimeAsync(0);

      // onSuccess is invoked manually here since the mocked tus.Upload
      // never calls it itself — the constructor call is all we assert on
      // in the other tests, but jobId derivation needs onSuccess to run.
      const [, opts] = tus.Upload.mock.calls[0];
      const onSuccessDone = opts.onSuccess();
      await vi.advanceTimersByTimeAsync(2000);
      await onSuccessDone;

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/bulk-import/status/abc123")
      );
    } finally {
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });
});

/**
 * The batch is one user action, so it gets exactly one ending.
 *
 * _pollJob used to own the ending itself — it removed the loading toast,
 * raised a success/error toast and called close() on every terminal branch.
 * That was correct when one request covered every file; since Task 9's
 * per-file tus loop it means file 1 of N closes the modal and declares
 * success while files 2..N keep uploading behind a dismissed toast.
 */
describe("FileUploadModal multi-file batch termination", () => {
  /** Drives the mocked tus.Upload for `count` files, giving each its own job id. */
  function armTus(tus, count) {
    for (let n = 1; n <= count; n++) {
      tus.Upload.mockImplementationOnce(function (file, opts) {
        const upload = {
          options: opts,
          url: `http://localhost:1080/api/uploads/tus/job${n}`,
          // The real client calls onSuccess once the last chunk lands; the
          // module-level mock never does, so drive it from start().
          start: () => opts.onSuccess(),
        };
        return upload;
      });
    }
  }

  function twoFiles() {
    return [
      new File(["a"], "one.md", { type: "text/markdown" }),
      new File(["b"], "two.md", { type: "text/markdown" }),
    ];
  }

  async function runBatch(statusForJob) {
    const tus = await import("tus-js-client");
    tus.Upload.mockClear();
    armTus(tus, 2);

    vi.mocked(toast.success).mockClear();
    vi.mocked(toast.error).mockClear();
    vi.mocked(toast.warning).mockClear();
    toast.__loadingHandle.remove.mockClear();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => ({
        ok: true,
        json: async () => statusForJob(url),
      }))
    );
    vi.useFakeTimers();

    const modal = new FileUploadModal();
    modal.open();
    modal._addFiles(twoFiles());
    const closeSpy = vi.spyOn(modal, "close");

    modal.modal.querySelector("#fumUpload").click();
    // Two files × one 2s poll tick each, plus slack.
    await vi.advanceTimersByTimeAsync(10000);

    return { modal, closeSpy };
  }

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("ends the batch once — not once per file — when every file succeeds", async () => {
    const { closeSpy } = await runBatch(() => ({
      status: "completed",
      progress: { processed: 1, total: 1, errors: 0 },
    }));

    expect(closeSpy).toHaveBeenCalledTimes(1);
    expect(toast.__loadingHandle.remove).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalledTimes(1);
    // Aggregated across the whole batch, not reported per file.
    expect(toast.success).toHaveBeenCalledWith(
      expect.stringContaining("2 Dateien")
    );
  });

  it("keeps the modal open and the toast alive until a failing second file is reached", async () => {
    const { modal, closeSpy } = await runBatch((url) =>
      url.includes("job1")
        ? { status: "completed", progress: { processed: 1, total: 1, errors: 0 } }
        : { status: "failed", progress: { processed: 0, total: 1, errors: 1 } }
    );

    // File 1 completing must not have ended anything: no success toast, and
    // the loading toast survived long enough for file 2 to be attempted.
    expect(toast.success).not.toHaveBeenCalled();
    const tus = await import("tus-js-client");
    expect(tus.Upload).toHaveBeenCalledTimes(2);

    // The failure ends the batch exactly once.
    expect(toast.error).toHaveBeenCalledTimes(1);
    expect(toast.__loadingHandle.remove).toHaveBeenCalledTimes(1);
    // A failed batch leaves the modal open so the user can retry.
    expect(closeSpy).not.toHaveBeenCalled();
    expect(modal.modal).not.toBeNull();
  });
});
