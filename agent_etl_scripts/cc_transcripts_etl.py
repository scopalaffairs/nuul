#!/usr/bin/env python3
"""
cc_transcripts_etl.py — Claude Code transcripts -> graph-shaped store.

Walks ~/.claude/projects/<project>/<session>.jsonl, normalizes every event into
nodes (Project, Session, Message, ToolCall) and edges (CONTAINS, REPLIES_TO,
IN_PROJECT, INVOKES, SUMMARIZES), and writes:

    - a SQLite db   (nodes, edges, plus an ingest_log for incrementality)
    - nodes.ndjson  (one JSON object per node)
    - edges.ndjson  (one JSON object per edge)

Design notes
------------
* Idempotent: every node/edge has a stable id; re-runs upsert, never duplicate.
* Incremental: a file is only re-parsed if its (size, mtime_ns) changed since the
  last successful ingest. Pass --full to force a re-parse of everything.
* Sink-agnostic: SQLite + NDJSON ship here. To target Knowledge Postgres, swap
  GraphStore for a Postgres-backed subclass with the same upsert_* methods, or
  just \\copy the NDJSON. The normalization layer doesn't care.
* Lossless-ish: tool_use / tool_result / thinking blocks are preserved. Raw
  message json is kept on each Message node under `raw` so nothing is thrown
  away before it reaches your graph.

Usage
-----
    python cc_transcripts_etl.py                       # incremental, default paths
    python cc_transcripts_etl.py --full                # re-parse everything
    python cc_transcripts_etl.py --root ~/.claude --out ./out --db ./out/cc.db
    python cc_transcripts_etl.py --no-thinking         # drop reasoning blocks
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional


# --------------------------------------------------------------------------- #
# Normalized graph entities
# --------------------------------------------------------------------------- #

@dataclass
class Node:
    id: str
    type: str  # Project | Session | Message | ToolCall
    props: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    src: str
    rel: str   # CONTAINS | REPLIES_TO | IN_PROJECT | INVOKES | SUMMARIZES
    dst: str
    props: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.src}|{self.rel}|{self.dst}"


def _sha1(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


def project_id(cwd: str) -> str:
    return "proj:" + _sha1(cwd or "<unknown>")


def session_id(sid: str) -> str:
    return "sess:" + sid


def message_id(uuid: str) -> str:
    return "msg:" + uuid


def tool_id(session: str, tool_use_id: str) -> str:
    return "tool:" + _sha1(session, tool_use_id)


# --------------------------------------------------------------------------- #
# Content flattening
# --------------------------------------------------------------------------- #

def flatten_content(content: Any, keep_thinking: bool) -> dict[str, Any]:
    """
    Claude Code message content is either a plain string (simple user turns) or a
    list of blocks: text / thinking / tool_use / tool_result. Reduce to a clean
    summary we can store and search on.
    """
    out = {
        "text": "",
        "thinking": "",
        "tool_uses": [],     # [{id, name, input}]
        "tool_results": [],  # [{tool_use_id, is_error, text}]
    }

    if content is None:
        return out
    if isinstance(content, str):
        out["text"] = content
        return out

    texts, thoughts = [], []
    for block in content:
        if not isinstance(block, dict):
            texts.append(str(block))
            continue
        btype = block.get("type")
        if btype == "text":
            texts.append(block.get("text", ""))
        elif btype == "thinking":
            if keep_thinking:
                thoughts.append(block.get("thinking", ""))
        elif btype == "tool_use":
            out["tool_uses"].append({
                "id": block.get("id"),
                "name": block.get("name"),
                "input": block.get("input"),
            })
        elif btype == "tool_result":
            rc = block.get("content")
            if isinstance(rc, list):
                rc = "\n".join(
                    b.get("text", "") for b in rc
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            out["tool_results"].append({
                "tool_use_id": block.get("tool_use_id"),
                "is_error": bool(block.get("is_error", False)),
                "text": rc if isinstance(rc, str) else json.dumps(rc, ensure_ascii=False),
            })
        # unknown block types are silently skipped; raw json is retained on Message

    out["text"] = "\n".join(t for t in texts if t).strip()
    out["thinking"] = "\n".join(t for t in thoughts if t).strip()
    return out


# --------------------------------------------------------------------------- #
# Per-file parse -> nodes + edges
# --------------------------------------------------------------------------- #

def parse_jsonl(path: Path, keep_thinking: bool) -> tuple[list[Node], list[Edge]]:
    nodes: dict[str, Node] = {}
    edges: dict[str, Edge] = {}
    seen_sessions: set[str] = set()
    summaries: list[tuple[str, str]] = []  # (summary_text, leaf_uuid)

    def put_node(n: Node) -> None:
        # last-writer-wins, but merge props so a later richer record wins fields
        if n.id in nodes:
            nodes[n.id].props.update({k: v for k, v in n.props.items() if v not in (None, "", [], {})})
        else:
            nodes[n.id] = n

    def put_edge(e: Edge) -> None:
        edges[e.id] = e

    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                print(f"  ! skip malformed line {path.name}:{lineno}", file=sys.stderr)
                continue

            rtype = rec.get("type")

            if rtype == "summary":
                summaries.append((rec.get("summary", ""), rec.get("leafUuid", "")))
                continue

            uuid = rec.get("uuid")
            sid = rec.get("sessionId")
            cwd = rec.get("cwd", "")
            if not uuid or not sid:
                continue  # not a threadable message event

            sess_id = session_id(sid)
            proj_id = project_id(cwd)

            # Project + Session nodes (once per session, enriched lazily)
            if sid not in seen_sessions:
                seen_sessions.add(sid)
                put_node(Node(proj_id, "Project", {
                    "cwd": cwd,
                    "name": Path(cwd).name if cwd else "<unknown>",
                }))
                put_node(Node(sess_id, "Session", {
                    "session_uuid": sid,
                    "cwd": cwd,
                    "version": rec.get("version"),
                    "git_branch": rec.get("gitBranch"),
                    "source_file": str(path),
                }))
                put_edge(Edge(sess_id, "IN_PROJECT", proj_id))

            msg = rec.get("message") or {}
            role = msg.get("role") or rtype  # "user"/"assistant", fallback to event type
            model = msg.get("model")
            ts = rec.get("timestamp")
            flat = flatten_content(msg.get("content"), keep_thinking)

            mid = message_id(uuid)
            put_node(Node(mid, "Message", {
                "session_uuid": sid,
                "role": role,
                "model": model,
                "timestamp": ts,
                "text": flat["text"],
                "thinking": flat["thinking"] or None,
                "is_sidechain": bool(rec.get("isSidechain", False)),
                "is_meta": bool(rec.get("isMeta", False)),
                "n_tool_uses": len(flat["tool_uses"]),
                "n_tool_results": len(flat["tool_results"]),
                "raw": rec,  # full event retained for downstream re-processing
            }))
            put_edge(Edge(sess_id, "CONTAINS", mid, {"timestamp": ts}))

            parent = rec.get("parentUuid")
            if parent:
                put_edge(Edge(mid, "REPLIES_TO", message_id(parent)))

            # ToolCall nodes (assistant invocations); pair results back by id
            for tu in flat["tool_uses"]:
                tu_id = tu.get("id") or _sha1(uuid, tu.get("name", ""))
                tnode = tool_id(sid, tu_id)
                put_node(Node(tnode, "ToolCall", {
                    "tool_use_id": tu_id,
                    "name": tu.get("name"),
                    "input": tu.get("input"),
                    "session_uuid": sid,
                }))
                put_edge(Edge(mid, "INVOKES", tnode))
            for tr in flat["tool_results"]:
                tr_id = tr.get("tool_use_id")
                if not tr_id:
                    continue
                tnode = tool_id(sid, tr_id)
                # attach result to the existing ToolCall node if present
                put_node(Node(tnode, "ToolCall", {
                    "tool_use_id": tr_id,
                    "result_text": tr.get("text"),
                    "is_error": tr.get("is_error"),
                    "session_uuid": sid,
                }))

    # SUMMARIZES edges (summary -> leaf message it titles)
    for text, leaf in summaries:
        if leaf and message_id(leaf) in nodes:
            sumid = "summary:" + _sha1(leaf, text)
            put_node(Node(sumid, "Summary", {"text": text, "leaf_uuid": leaf}))
            put_edge(Edge(sumid, "SUMMARIZES", message_id(leaf)))

    # roll session-level aggregates from its messages
    _enrich_sessions(nodes, edges)

    return list(nodes.values()), list(edges.values())


def _enrich_sessions(nodes: dict[str, Node], edges: dict[str, Edge]) -> None:
    by_session: dict[str, list[Node]] = {}
    for n in nodes.values():
        if n.type == "Message":
            by_session.setdefault(n.props["session_uuid"], []).append(n)
    for sid, msgs in by_session.items():
        snode = nodes.get(session_id(sid))
        if not snode:
            continue
        times = sorted(t for t in (m.props.get("timestamp") for m in msgs) if t)
        models = {m.props.get("model") for m in msgs if m.props.get("model")}
        snode.props.update({
            "message_count": len(msgs),
            "started_at": times[0] if times else None,
            "ended_at": times[-1] if times else None,
            "models": sorted(models),
        })


# --------------------------------------------------------------------------- #
# Store (SQLite + NDJSON). Subclass / replace to target Postgres.
# --------------------------------------------------------------------------- #

class GraphStore:
    def __init__(self, db_path: Path, out_dir: Path):
        self.out_dir = out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS nodes (
                id    TEXT PRIMARY KEY,
                type  TEXT NOT NULL,
                props TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS edges (
                id    TEXT PRIMARY KEY,
                src   TEXT NOT NULL,
                rel   TEXT NOT NULL,
                dst   TEXT NOT NULL,
                props TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(type);
            CREATE INDEX IF NOT EXISTS idx_edges_rel  ON edges(rel);
            CREATE INDEX IF NOT EXISTS idx_edges_src  ON edges(src);
            CREATE INDEX IF NOT EXISTS idx_edges_dst  ON edges(dst);
            CREATE TABLE IF NOT EXISTS ingest_log (
                source_file TEXT PRIMARY KEY,
                size        INTEGER,
                mtime_ns    INTEGER,
                ingested_at TEXT
            );
        """)
        self.db.commit()

    def already_current(self, path: Path) -> bool:
        st = path.stat()
        row = self.db.execute(
            "SELECT size, mtime_ns FROM ingest_log WHERE source_file = ?",
            (str(path),),
        ).fetchone()
        return bool(row and row[0] == st.st_size and row[1] == st.st_mtime_ns)

    def mark_ingested(self, path: Path) -> None:
        st = path.stat()
        self.db.execute(
            "INSERT INTO ingest_log(source_file, size, mtime_ns, ingested_at) "
            "VALUES (?,?,?,?) ON CONFLICT(source_file) DO UPDATE SET "
            "size=excluded.size, mtime_ns=excluded.mtime_ns, ingested_at=excluded.ingested_at",
            (str(path), st.st_size, st.st_mtime_ns, datetime.now(timezone.utc).isoformat()),
        )

    def upsert_nodes(self, nodes: Iterable[Node]) -> int:
        rows = [(n.id, n.type, json.dumps(n.props, ensure_ascii=False, default=str)) for n in nodes]
        self.db.executemany(
            "INSERT INTO nodes(id, type, props) VALUES (?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET type=excluded.type, props=excluded.props",
            rows,
        )
        return len(rows)

    def upsert_edges(self, edges: Iterable[Edge]) -> int:
        rows = [(e.id, e.src, e.rel, e.dst, json.dumps(e.props, ensure_ascii=False, default=str)) for e in edges]
        self.db.executemany(
            "INSERT INTO edges(id, src, rel, dst, props) VALUES (?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET src=excluded.src, rel=excluded.rel, "
            "dst=excluded.dst, props=excluded.props",
            rows,
        )
        return len(rows)

    def commit(self) -> None:
        self.db.commit()

    def dump_ndjson(self) -> tuple[int, int]:
        n = e = 0
        with (self.out_dir / "nodes.ndjson").open("w", encoding="utf-8") as fh:
            for row in self.db.execute("SELECT id, type, props FROM nodes"):
                fh.write(json.dumps({"id": row[0], "type": row[1], **json.loads(row[2])}, ensure_ascii=False) + "\n")
                n += 1
        with (self.out_dir / "edges.ndjson").open("w", encoding="utf-8") as fh:
            for row in self.db.execute("SELECT src, rel, dst, props FROM edges"):
                fh.write(json.dumps({"src": row[0], "rel": row[1], "dst": row[2], **json.loads(row[3])}, ensure_ascii=False) + "\n")
                e += 1
        return n, e


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #

def iter_transcripts(root: Path) -> Iterator[Path]:
    projects = root / "projects"
    if not projects.is_dir():
        print(f"! no projects dir at {projects}", file=sys.stderr)
        return
    yield from sorted(projects.rglob("*.jsonl"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="~/.claude", help="Claude Code home (default ~/.claude)")
    ap.add_argument("--out", default="./cc_graph", help="output dir for NDJSON")
    ap.add_argument("--db", default=None, help="SQLite path (default <out>/cc.db)")
    ap.add_argument("--full", action="store_true", help="re-parse all files, ignore ingest_log")
    ap.add_argument("--no-thinking", action="store_true", help="drop thinking/reasoning blocks")
    args = ap.parse_args()

    root = Path(os.path.expanduser(args.root))
    out = Path(os.path.expanduser(args.out))
    db_path = Path(os.path.expanduser(args.db)) if args.db else out / "cc.db"
    out.mkdir(parents=True, exist_ok=True)

    store = GraphStore(db_path, out)
    files = list(iter_transcripts(root))
    print(f"found {len(files)} transcript(s) under {root}/projects")

    parsed = skipped = total_nodes = total_edges = 0
    for path in files:
        if not args.full and store.already_current(path):
            skipped += 1
            continue
        nodes, edges = parse_jsonl(path, keep_thinking=not args.no_thinking)
        total_nodes += store.upsert_nodes(nodes)
        total_edges += store.upsert_edges(edges)
        store.mark_ingested(path)
        parsed += 1
    store.commit()

    n, e = store.dump_ndjson()
    print(f"parsed={parsed} skipped={skipped}  upserted nodes={total_nodes} edges={total_edges}")
    print(f"graph now holds nodes={n} edges={e}")
    print(f"-> {db_path}")
    print(f"-> {out/'nodes.ndjson'}")
    print(f"-> {out/'edges.ndjson'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())