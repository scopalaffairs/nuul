const WORK_FIELDS = ["title", "status"];

export class WorkRequestError extends Error {
  constructor(status, detail) {
    const description = typeof detail === "string" ? detail : JSON.stringify(detail);
    super(description || `Work request failed with HTTP ${status}`);
    this.name = "WorkRequestError";
    this.status = status;
    this.detail = detail;
  }
}

export class WorkConflictError extends WorkRequestError {
  constructor(currentRevisionId, detail) {
    super(409, detail);
    this.name = "WorkConflictError";
    this.currentRevisionId = currentRevisionId;
  }
}

function endpoint(apiBase, suffix = "") {
  const base = String(apiBase ?? "").replace(/\/$/, "");
  return `${base}/api/works${suffix}`;
}

async function readJson(response) {
  if (response.status === 204) return { body: null, parsed: false };
  try {
    return { body: await response.json(), parsed: true };
  } catch {
    return { body: null, parsed: false };
  }
}

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

async function request(url, options = {}, expected = isObject, expectedDetail = "Expected a JSON Work API response") {
  const response = await fetch(url, {
    ...options,
    headers: options.body ? { "Content-Type": "application/json" } : undefined,
  });
  const { body, parsed } = await readJson(response);
  if (response.ok) {
    if (!parsed || !expected(body)) throw new WorkRequestError(response.status, expectedDetail);
    return body;
  }

  const envelope = body?.detail;
  if (response.status === 409) {
    const currentRevisionId = envelope?.current_revision_id ?? body?.current_revision_id ?? null;
    const detail = envelope && typeof envelope === "object" && "detail" in envelope
      ? envelope.detail
      : (envelope ?? response.statusText);
    throw new WorkConflictError(currentRevisionId, detail);
  }
  throw new WorkRequestError(response.status, envelope ?? response.statusText);
}

function toWireNode(node) {
  return {
    node_id: node.nodeId,
    parent_node_id: node.parentNodeId,
    note_id: node.noteId,
    position: node.position,
    kind: node.kind,
    title_override: node.titleOverride,
    synopsis: node.synopsis,
    node_status: node.nodeStatus,
    target_words: node.targetWords,
    include_in_compile: node.includeInCompile,
    metadata: node.metadata,
  };
}

function toWireDocument(document) {
  const wire = {
    title: document.title,
    work_type: document.workType,
    status: document.status,
    nodes: (document.nodes ?? []).map(toWireNode),
  };
  for (const field of WORK_FIELDS) {
    if (wire[field] === undefined) delete wire[field];
  }
  if (wire.work_type === undefined) delete wire.work_type;
  return wire;
}

function fromWireNode(node) {
  return {
    nodeId: node.node_id,
    parentNodeId: node.parent_node_id ?? null,
    noteId: node.note_id ?? null,
    position: node.position,
    kind: node.kind,
    titleOverride: node.title_override ?? null,
    synopsis: node.synopsis ?? null,
    nodeStatus: node.node_status,
    targetWords: node.target_words ?? null,
    includeInCompile: node.include_in_compile,
    metadata: node.metadata ?? {},
    noteMissing: Boolean(node.note_missing),
  };
}

function fromWireWork(work) {
  const mapped = {
    workId: work.work_id,
    revisionId: work.revision_id,
    title: work.title,
    workType: work.work_type,
    status: work.status,
  };
  if (Array.isArray(work.nodes)) mapped.nodes = work.nodes.map(fromWireNode);
  return mapped;
}

export async function createWork(apiBase, document) {
  const body = await request(endpoint(apiBase), {
    method: "POST",
    body: JSON.stringify(toWireDocument(document)),
  });
  return fromWireWork(body);
}

export async function listWorks(apiBase) {
  const rows = await request(endpoint(apiBase), {}, Array.isArray, "Expected a JSON array of Works");
  return rows.map(fromWireWork);
}

export async function loadWork(apiBase, id) {
  return fromWireWork(await request(endpoint(apiBase, `/${encodeURIComponent(id)}`)));
}

export async function replaceWork(apiBase, work) {
  const body = await request(endpoint(apiBase, `/${encodeURIComponent(work.workId)}`), {
    method: "PUT",
    body: JSON.stringify({
      ...toWireDocument(work),
      base_revision_id: work.revisionId,
    }),
  });
  return { changed: Boolean(body.changed), work: fromWireWork(body.work) };
}

export async function deleteWork(apiBase, id) {
  const body = await request(endpoint(apiBase, `/${encodeURIComponent(id)}`), { method: "DELETE" });
  return { success: Boolean(body.success), workId: body.work_id };
}
