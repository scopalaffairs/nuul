"""The Mac client: which sessions it finds and how its queue treats a rejected batch. Needs no database."""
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


def test_rejected_batch_is_set_aside_and_the_queue_goes_on(tmp_path):
    def envelope(sid):
        return {"provider": "codex", "workspace": "w", "source_id": sid, "messages": []}

    sent = []

    def transport(path):
        e = json.loads(path.read_text())
        sent.append(e["source_id"])
        if e["source_id"] == "bad":
            raise client.Rejected("no")
        return {"durable": True, "source_key": client.digest([e["provider"], e["workspace"], e["source_id"]])}

    for _ in range(2):  # the second attempt is refused without sending it again
        with pytest.raises(client.Rejected):
            client.send(envelope("bad"), tmp_path, transport)
    assert client.send(envelope("good"), tmp_path, transport)["durable"]
    assert sent == ["bad", "good"]
    assert len(list((tmp_path / "rejected").iterdir())) == 1
    assert not list((tmp_path / "pending").iterdir())
