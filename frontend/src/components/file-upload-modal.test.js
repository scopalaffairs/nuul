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
import { describe, it, expect, vi } from "vitest";
import { FileUploadModal } from "./file-upload-modal.js";

vi.mock("tus-js-client", () => {
  const startMock = vi.fn();
  return {
    Upload: vi.fn().mockImplementation((file, opts) => ({
      start: startMock,
      options: opts,
      url: "http://localhost:1080/api/uploads/tus/abc123",
    })),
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
