"""The Mac client finds Codex sessions before and after Codex compresses them. Needs no database."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from scripts.nuul_sync import client


@pytest.mark.skipif(not shutil.which("zstd"), reason="zstd CLI not installed")
def test_compressed_sessions_sync_once_and_newest_first(tmp_path, monkeypatch, capsys):
    folder = tmp_path / ".codex/sessions/2026/12/16"
    folder.mkdir(parents=True)

    def session(sid, mtime):
        path = folder / f"rollout-{sid}.jsonl"
        events = [{"type": "session_meta", "payload": {"id": sid, "cwd": "/w"}},
                  {"type": "response_item", "payload": {"type": "message", "id": "m1", "role": "user",
                                                        "content": [{"type": "input_text", "text": "Grüße"}]}}]
        path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8")
        os.utime(path, (mtime, mtime))
        return path

    def compress(path):
        subprocess.run(["zstd", "-q", "--rm", str(path)], check=True)

    sent = []

    def transport(path, host):
        e = json.loads(path.read_text())
        sent.append((e["source_id"], e["messages"][0]["content"]))
        return {"durable": True, "source_key": client.digest([e["provider"], e["workspace"], e["source_id"]]),
                "inserted": 1, "conflicts": 0}

    monkeypatch.setattr(client, "ssh_transport", transport)
    monkeypatch.setattr(sys, "argv", ["client", "--state", str(tmp_path / "state"), "--home", str(tmp_path)])

    compress(session("old", 1_000))
    plain = session("new", 2_000)
    assert client.main() == 0
    assert sent == [("new", "Grüße"), ("old", "Grüße")]

    compress(plain)
    assert client.main() == 0
    assert len(sent) == 2
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["unchanged_files"] == 2
