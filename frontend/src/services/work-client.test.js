import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  WorkConflictError,
  WorkRequestError,
  createWork,
  deleteWork,
  listWorks,
  loadWork,
  replaceWork,
} from "./work-client.js";

const NODE = {
  nodeId: "10000000-0000-4000-8000-000000000001",
  parentNodeId: null,
  noteId: "20000000-0000-4000-8000-000000000001",
  position: 0,
  kind: "section",
  titleOverride: "Opening",
  synopsis: "The central claim",
  nodeStatus: "revision",
  targetWords: 900,
  includeInCompile: true,
  metadata: { source_key: "metadata keys are opaque", nested: { keep_me: true } },
  noteMissing: false,
};

const WORK = {
  workId: "30000000-0000-4000-8000-000000000001",
  revisionId: "40000000-0000-4000-8000-000000000001",
  title: "Essay",
  workType: "essay",
  status: "active",
  nodes: [NODE],
};

function response(body, { status = 200, statusText = "OK" } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    json: vi.fn().mockResolvedValue(body),
  };
}

function malformedJsonResponse({ status = 200, statusText = "OK" } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    json: vi.fn().mockRejectedValue(new SyntaxError("Unexpected end of JSON input")),
  };
}

function wireNode(overrides = {}) {
  return {
    node_id: NODE.nodeId,
    parent_node_id: null,
    note_id: NODE.noteId,
    position: 0,
    kind: "section",
    title_override: "Opening",
    synopsis: "The central claim",
    node_status: "revision",
    target_words: 900,
    include_in_compile: true,
    metadata: { source_key: "metadata keys are opaque", nested: { keep_me: true } },
    note_missing: false,
    ...overrides,
  };
}

let originalFetch;

beforeEach(() => {
  originalFetch = globalThis.fetch;
  globalThis.fetch = vi.fn();
});

afterEach(() => {
  globalThis.fetch = originalFetch;
});

describe("Work HTTP boundary", () => {
  it("creates a Work with snake_case only at the wire boundary", async () => {
    globalThis.fetch.mockResolvedValue(response({
      work_id: WORK.workId,
      revision_id: WORK.revisionId,
      title: WORK.title,
      work_type: WORK.workType,
      status: WORK.status,
      nodes: [wireNode()],
    }, { status: 201 }));

    const created = await createWork("https://api.example", {
      title: WORK.title,
      workType: WORK.workType,
      status: WORK.status,
      nodes: [NODE],
    });

    expect(globalThis.fetch).toHaveBeenCalledWith(
      "https://api.example/api/works",
      expect.objectContaining({ method: "POST" }),
    );
    const sent = JSON.parse(globalThis.fetch.mock.calls[0][1].body);
    expect(sent).toEqual({
      title: "Essay",
      work_type: "essay",
      status: "active",
      nodes: [{
        node_id: NODE.nodeId,
        parent_node_id: null,
        note_id: NODE.noteId,
        position: 0,
        kind: "section",
        title_override: "Opening",
        synopsis: "The central claim",
        node_status: "revision",
        target_words: 900,
        include_in_compile: true,
        metadata: { source_key: "metadata keys are opaque", nested: { keep_me: true } },
      }],
    });
    expect(created).toEqual(WORK);
  });

  it("sends the current revision as the optimistic base", async () => {
    globalThis.fetch.mockResolvedValue(response({
      changed: true,
      work: {
        work_id: WORK.workId,
        revision_id: "40000000-0000-4000-8000-000000000002",
        title: WORK.title,
        work_type: WORK.workType,
        status: WORK.status,
        nodes: [wireNode()],
      },
    }));

    const result = await replaceWork("", WORK);

    const [url, options] = globalThis.fetch.mock.calls[0];
    expect(url).toBe(`/api/works/${encodeURIComponent(WORK.workId)}`);
    expect(options.method).toBe("PUT");
    expect(JSON.parse(options.body).base_revision_id).toBe(WORK.revisionId);
    expect(result).toMatchObject({
      changed: true,
      work: { workId: WORK.workId, revisionId: "40000000-0000-4000-8000-000000000002" },
    });
  });

  it("maps list summaries and nested node annotations into camelCase", async () => {
    globalThis.fetch
      .mockResolvedValueOnce(response([{
        work_id: WORK.workId,
        revision_id: WORK.revisionId,
        title: WORK.title,
        work_type: WORK.workType,
        status: WORK.status,
      }]))
      .mockResolvedValueOnce(response({
        work_id: WORK.workId,
        revision_id: WORK.revisionId,
        title: WORK.title,
        work_type: WORK.workType,
        status: WORK.status,
        nodes: [wireNode({ note_missing: true })],
      }));

    expect(await listWorks("/root")).toEqual([{
      workId: WORK.workId,
      revisionId: WORK.revisionId,
      title: "Essay",
      workType: "essay",
      status: "active",
    }]);
    const loaded = await loadWork("/root", "work/id");
    expect(globalThis.fetch.mock.calls[1][0]).toBe("/root/api/works/work%2Fid");
    expect(loaded.nodes[0]).toEqual({ ...NODE, noteMissing: true });
  });

  it("maps the delete response without leaking snake_case", async () => {
    globalThis.fetch.mockResolvedValue(response({ success: true, work_id: WORK.workId }));

    await expect(deleteWork("", WORK.workId)).resolves.toEqual({
      success: true,
      workId: WORK.workId,
    });
    expect(globalThis.fetch).toHaveBeenCalledWith(
      `/api/works/${encodeURIComponent(WORK.workId)}`,
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("throws a WorkConflictError carrying the server revision on 409", async () => {
    globalThis.fetch.mockResolvedValue(response({
      detail: {
        detail: "Work changed",
        current_revision_id: "40000000-0000-4000-8000-000000000099",
      },
    }, { status: 409, statusText: "Conflict" }));

    const error = await replaceWork("", WORK).catch((caught) => caught);

    expect(error).toBeInstanceOf(WorkConflictError);
    expect(error).toBeInstanceOf(WorkRequestError);
    expect(error.status).toBe(409);
    expect(error.detail).toBe("Work changed");
    expect(error.currentRevisionId).toBe("40000000-0000-4000-8000-000000000099");
  });

  it("throws WorkRequestError with status and structured detail for other failures", async () => {
    const detail = { code: "invalid_work", fields: ["title"] };
    globalThis.fetch.mockResolvedValue(response({ detail }, { status: 400, statusText: "Bad Request" }));

    const error = await createWork("", { title: "", nodes: [] }).catch((caught) => caught);

    expect(error).toBeInstanceOf(WorkRequestError);
    expect(error).not.toBeInstanceOf(WorkConflictError);
    expect(error.status).toBe(400);
    expect(error.detail).toEqual(detail);
  });

  it("rejects malformed JSON from a successful Work response as a protocol error", async () => {
    globalThis.fetch.mockResolvedValue(malformedJsonResponse());

    const error = await loadWork("", WORK.workId).catch((caught) => caught);

    expect(error).toBeInstanceOf(WorkRequestError);
    expect(error.status).toBe(200);
    expect(error.detail).toBe("Expected a JSON Work API response");
  });

  it("rejects a successful 204 Work response as a protocol error", async () => {
    globalThis.fetch.mockResolvedValue(response(null, { status: 204, statusText: "No Content" }));

    const error = await deleteWork("", WORK.workId).catch((caught) => caught);

    expect(error).toBeInstanceOf(WorkRequestError);
    expect(error.status).toBe(204);
    expect(error.detail).toBe("Expected a JSON Work API response");
  });

  it("rejects a successful non-array Work list as a protocol error", async () => {
    globalThis.fetch.mockResolvedValue(response({ works: [] }));

    const error = await listWorks("").catch((caught) => caught);

    expect(error).toBeInstanceOf(WorkRequestError);
    expect(error.status).toBe(200);
    expect(error.detail).toBe("Expected a JSON array of Works");
  });
});
