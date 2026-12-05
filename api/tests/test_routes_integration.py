"""
Integration tests for API routes

These tests hit the actual database and test full request/response cycles.
Run with: pytest tests/test_routes_integration.py -v
"""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime


@pytest.fixture(scope="module")
def client():
    """Create test client with real app."""
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def test_session_id():
    """Generate unique test session ID."""
    return f"test_session_{datetime.utcnow().timestamp()}"


class TestIntegrationHealth:
    """Integration tests for health endpoints."""
    
    def test_health_check_database_connection(self, client):
        """Test health check verifies database connectivity."""
        response = client.get("/health")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] in ["healthy", "degraded"]
        assert "PostgreSQL + pgvector" in data["components"]["database"]

    def test_root_advertises_required_works_router(self, client):
        response = client.get("/")
        assert response.status_code == 200
        assert response.json()["endpoints"]["works"] == "/api/works"


class TestIntegrationMessages:
    """Integration tests for message operations."""
    
    def test_create_and_retrieve_message(self, client, test_session_id):
        """Test full message lifecycle: create → classify → retrieve."""
        # Create message
        create_response = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "This is an integration test message",
            "role": "user"
        })
        
        assert create_response.status_code == 200
        message_data = create_response.json()
        assert message_data["success"] is True
        assert message_data["content"] == "This is an integration test message"

        message_id = message_data["message_id"]

        # Retrieve conversation
        conv_response = client.get(f"/api/conversations/{test_session_id}")
        assert conv_response.status_code == 200

        conv_data = conv_response.json()
        assert conv_data["session_id"] == test_session_id
        assert message_id in [m["id"] for m in conv_data["messages"]]
    
    def test_title_names_a_new_conversation_but_never_renames_one(self, client, test_session_id):
        url = "/api/messages?auto_embed=false&auto_build_edges=false"
        session_id = f"{test_session_id}_titled"  # the module-wide session already exists by now
        first = client.post(url, json={
            "session_id": session_id, "content": "Titled note", "title": "  Korrelationen KW47  ",
        })
        assert first.status_code == 200

        later = client.post(url, json={
            "session_id": session_id, "content": "Second note", "title": "Other title",
        })
        assert later.status_code == 200

        assert client.get(f"/api/conversations/{session_id}").json()["title"] == "Korrelationen KW47"

    def test_chat_with_ai(self, client, test_session_id):
        """Test AI chat endpoint with conversation context."""
        response = client.post("/api/messages/chat", json={
            "session_id": f"{test_session_id}_chat",
            "content": "What is 2+2?",
            "role": "user"
        })
        
        assert response.status_code == 200
        data = response.json()
        assert "user_message" in data
        assert "ai_response" in data


class TestIntegrationAnalytics:
    """Integration tests for analytics."""
    
    def test_search_returns_results(self, client):
        """Test search returns actual database results."""
        response = client.get("/api/analytics/search?query=test&limit=5")
        
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        assert isinstance(data["results"], list)


class TestIntegrationBulkImport:
    """Integration tests for bulk import."""
    
    def test_upload_markdown_file(self, client):
        """Test uploading a markdown file."""
        import io
        
        markdown_content = b"# Test Document\n\nThis is a test markdown file."
        files = {"files": ("test.md", io.BytesIO(markdown_content), "text/markdown")}

        # auto_tag/cluster must be off here: TestClient runs the endpoint's
        # background task synchronously in this process, and the full
        # classification+clustering pipeline gets the test runner OOM-killed
        # (exit 137) inside the container's 4GiB cgroup.
        response = client.post(
            "/api/bulk-import/upload",
            files=files,
            data={"auto_tag": "false", "cluster": "false"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "processing"
        assert data["job_id"]


class TestIntegrationErrorCases:
    """Integration tests for error handling."""
    
    def test_invalid_session_id_format(self, client):
        """Test error handling for invalid input."""
        response = client.post("/api/messages", json={
            "session_id": "",  # Empty session_id
            "content": "Test",
            "role": "user"
        })
        
        # Should return validation error or handle gracefully
        assert response.status_code in [200, 422]
    
    def test_nonexistent_conversation(self, client):
        """Test retrieving non-existent conversation."""
        response = client.get("/api/conversations/nonexistent_session_999999")

        # Should return 404 or empty conversation
        assert response.status_code in [200, 404]


class TestIntegrationRecentMessages:
    """Integration tests for GET /api/messages/recent."""

    def test_recent_includes_newly_created_message(self, client, test_session_id):
        create_response = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Recent-notes integration test message",
            "role": "user",
        })
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]

        response = client.get("/api/messages/recent?limit=50")
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        ids = [r["message_id"] for r in data["results"]]
        assert message_id in ids

    def test_recent_respects_limit(self, client):
        response = client.get("/api/messages/recent?limit=3")
        assert response.status_code == 200
        assert len(response.json()["results"]) <= 3

    def test_recent_orders_most_recent_first(self, client, test_session_id):
        first_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Older of the two ordering-test messages",
            "role": "user",
        }).json()["message_id"]

        second_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Newer of the two ordering-test messages",
            "role": "user",
        }).json()["message_id"]

        response = client.get("/api/messages/recent?limit=50")
        ids = [r["message_id"] for r in response.json()["results"]]
        assert ids.index(second_id) < ids.index(first_id)


class TestIntegrationDeleteMessage:
    """Integration tests for DELETE /api/messages/{id}."""

    def test_delete_removes_message_and_cascades(self, client, test_session_id):
        import uuid
        from models import (
            SessionLocal, Classification, ClassificationTag,
            KBEdge, KBEdgeUpdateLog, KBSuggestionCache,
        )

        create_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete",
                "content": "Message to be deleted in cascade test",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]
        msg_uuid = uuid.UUID(message_id)

        # kb_edge.source_id/target_id carry real FKs to messages(id), so the
        # counterpart needs to be an actual row, not a random UUID.
        other_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete",
                "content": "Edge counterpart message",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        other_id = uuid.UUID(other_response.json()["message_id"])

        # Seed derived KB rows directly — this test only cares that delete
        # cascades correctly, not that the real classification/embedding
        # pipeline produced them.
        db = SessionLocal()
        try:
            classification = Classification(
                message_id=msg_uuid, intent="test_intent", confidence=90, summary="test"
            )
            db.add(classification)
            db.commit()
            db.refresh(classification)
            classification_id = classification.id

            db.add(ClassificationTag(classification_id=classification_id, tag="test-tag"))

            db.add(KBEdge(
                source_id=msg_uuid, target_id=other_id,
                semantic_weight=0.5, shared_tag_weight=0, conversation_weight=0,
                weight=0.5,
            ))
            db.add(KBEdge(
                source_id=other_id, target_id=msg_uuid,
                semantic_weight=0.5, shared_tag_weight=0, conversation_weight=0,
                weight=0.5,
            ))
            db.add(KBEdgeUpdateLog(message_id=msg_uuid))
            db.add(KBSuggestionCache(
                message_id=msg_uuid, input_hash=f"testhash{msg_uuid.hex}", suggestions=[],
            ))
            db.commit()
        finally:
            db.close()

        response = client.delete(f"/api/messages/{message_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["deleted"] == message_id
        assert data["status"] == "success"

        db = SessionLocal()
        try:
            assert db.query(Classification).filter(
                Classification.message_id == msg_uuid).count() == 0
            assert db.query(ClassificationTag).filter(
                ClassificationTag.classification_id == classification_id).count() == 0
            assert db.query(KBEdge).filter(KBEdge.source_id == msg_uuid).count() == 0
            assert db.query(KBEdge).filter(KBEdge.target_id == msg_uuid).count() == 0
            assert db.query(KBEdgeUpdateLog).filter(
                KBEdgeUpdateLog.message_id == msg_uuid).count() == 0
            assert db.query(KBSuggestionCache).filter(
                KBSuggestionCache.message_id == msg_uuid).count() == 0
        finally:
            db.close()

        get_response = client.get(f"/api/messages/{message_id}")
        assert get_response.status_code == 404

        # Cleanup: the edge counterpart is only test fixture data, not the
        # subject under test — remove it so runs don't pile up in the DB.
        client.delete(f"/api/messages/{other_id}")

    def test_delete_nonexistent_returns_404(self, client):
        import uuid
        response = client.delete(f"/api/messages/{uuid.uuid4()}")
        assert response.status_code == 404

    def test_delete_invalid_id_returns_400(self, client):
        response = client.delete("/api/messages/not-a-uuid")
        assert response.status_code == 400

    def test_delete_twice_returns_404_second_time(self, client, test_session_id):
        create_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete_twice",
                "content": "Message deleted twice",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        message_id = create_response.json()["message_id"]

        first = client.delete(f"/api/messages/{message_id}")
        assert first.status_code == 200

        second = client.delete(f"/api/messages/{message_id}")
        assert second.status_code == 404


class TestIntegrationConversationDetail:
    """Integration tests for GET /api/conversations/{id} message fields."""

    def test_identical_save_is_a_noop(self, client, test_session_id):
        session_id = f"{test_session_id}_identical_save"
        content = "Opening this note must not count as an edit"
        create_response = client.post(
            "/api/messages",
            json={"session_id": session_id, "content": content, "role": "user"},
            params={"auto_embed": "false"},
        )
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]

        before = client.get(f"/api/messages/{message_id}").json()
        save_response = client.put(
            f"/api/messages/{message_id}",
            json={"content": content},
            params={"auto_classify": "false", "auto_embed": "false"},
        )
        after = client.get(f"/api/messages/{message_id}").json()

        assert save_response.status_code == 200
        assert save_response.json()["status"] == "unchanged"
        assert save_response.json()["updated"] is False
        assert after["updated_at"] == before["updated_at"]

    def test_edited_message_updated_at_differs_from_created_at(self, client, test_session_id):
        session_id = f"{test_session_id}_updated_at"
        create_response = client.post(
            "/api/messages",
            json={
                "session_id": session_id,
                "content": "Original content before edit",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]

        edit_response = client.put(
            f"/api/messages/{message_id}",
            json={"content": "Edited content after edit"},
            params={"auto_classify": "false", "auto_embed": "false"},
        )
        assert edit_response.status_code == 200

        conv_response = client.get(f"/api/conversations/{session_id}")
        assert conv_response.status_code == 200
        conv_data = conv_response.json()
        message = next(m for m in conv_data["messages"] if m["id"] == message_id)

        assert message["updated_at"] is not None
        assert message["updated_at"] != message["created_at"]


class TestIntegrationMessageRevisions:
    """Stable note IDs point at immutable content revisions."""

    def test_create_exposes_initial_revision_and_history(self, client, test_session_id):
        content = "The first immutable snapshot"
        create_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_initial_revision",
                "content": content,
                "role": "user",
            },
            params={"auto_embed": "false"},
        )

        assert create_response.status_code == 200
        created = create_response.json()
        revision_id = created["revision_id"]

        note_response = client.get(f"/api/messages/{created['message_id']}")
        assert note_response.status_code == 200
        assert note_response.json()["revision_id"] == revision_id

        history_response = client.get(
            f"/api/messages/{created['message_id']}/revisions"
        )
        assert history_response.status_code == 200
        history = history_response.json()
        assert history["current_revision_id"] == revision_id
        assert [(item["id"], item["content"]) for item in history["revisions"]] == [
            (revision_id, content)
        ]
        assert history["revisions"][0]["parent_revision_id"] is None
        assert history["revisions"][0]["save_kind"] == "initial"

    def test_changed_save_appends_snapshot_but_identical_save_does_not(
        self, client, test_session_id
    ):
        original = "Original snapshot"
        changed = "Changed snapshot"
        created = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_append_revision",
                "content": original,
                "role": "user",
            },
            params={"auto_embed": "false"},
        ).json()

        update_response = client.put(
            f"/api/messages/{created['message_id']}",
            json={
                "content": changed,
                "base_revision_id": created["revision_id"],
                "edit_session_id": "editing-session-1",
                "save_kind": "autosave",
            },
            params={"auto_classify": "false", "auto_embed": "false"},
        )
        assert update_response.status_code == 200
        updated = update_response.json()
        assert updated["status"] == "updated"
        assert updated["revision_id"] != created["revision_id"]

        unchanged_response = client.put(
            f"/api/messages/{created['message_id']}",
            json={
                "content": changed,
                "base_revision_id": updated["revision_id"],
                "edit_session_id": "editing-session-1",
                "save_kind": "autosave",
            },
            params={"auto_classify": "false", "auto_embed": "false"},
        )
        assert unchanged_response.status_code == 200
        assert unchanged_response.json()["status"] == "unchanged"
        assert unchanged_response.json()["revision_id"] == updated["revision_id"]

        history = client.get(
            f"/api/messages/{created['message_id']}/revisions"
        ).json()
        assert history["current_revision_id"] == updated["revision_id"]
        assert len(history["revisions"]) == 2
        current, initial = history["revisions"]
        assert current["content"] == changed
        assert current["parent_revision_id"] == created["revision_id"]
        assert current["edit_session_id"] == "editing-session-1"
        assert initial["id"] == created["revision_id"]
        assert initial["content"] == original

    def test_stale_base_revision_is_rejected(self, client, test_session_id):
        created = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_revision_conflict",
                "content": "Shared starting point",
                "role": "user",
            },
            params={"auto_embed": "false"},
        ).json()
        first_update = client.put(
            f"/api/messages/{created['message_id']}",
            json={
                "content": "Saved by editor one",
                "base_revision_id": created["revision_id"],
            },
            params={"auto_embed": "false"},
        ).json()

        stale_update = client.put(
            f"/api/messages/{created['message_id']}",
            json={
                "content": "Would overwrite editor one",
                "base_revision_id": created["revision_id"],
            },
            params={"auto_embed": "false"},
        )

        assert stale_update.status_code == 409
        detail = stale_update.json()["detail"]
        assert detail["code"] == "revision_conflict"
        assert detail["current_revision_id"] == first_update["revision_id"]
        assert client.get(
            f"/api/messages/{created['message_id']}"
        ).json()["content"] == "Saved by editor one"

    def test_restore_appends_a_new_revision(self, client, test_session_id):
        created = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_restore_revision",
                "content": "Version worth restoring",
                "role": "user",
            },
            params={"auto_embed": "false"},
        ).json()
        changed = client.put(
            f"/api/messages/{created['message_id']}",
            json={
                "content": "Later version",
                "base_revision_id": created["revision_id"],
            },
            params={"auto_embed": "false"},
        ).json()

        restore_response = client.post(
            f"/api/messages/{created['message_id']}/revisions/"
            f"{created['revision_id']}/restore",
            json={
                "base_revision_id": changed["revision_id"],
                "edit_session_id": "restore-session",
            },
            params={"auto_embed": "false"},
        )

        assert restore_response.status_code == 200
        restored = restore_response.json()
        assert restored["revision_id"] not in {
            created["revision_id"], changed["revision_id"]
        }
        assert restored["content"] == "Version worth restoring"

        history = client.get(
            f"/api/messages/{created['message_id']}/revisions"
        ).json()
        assert len(history["revisions"]) == 3
        head = history["revisions"][0]
        assert head["id"] == restored["revision_id"]
        assert head["parent_revision_id"] == changed["revision_id"]
        assert head["restored_from_revision_id"] == created["revision_id"]
        assert head["save_kind"] == "restore"

    def test_direct_message_insert_still_gets_an_initial_revision(
        self, client, test_session_id
    ):
        """Protect legacy import/chat paths that construct Message directly."""
        from models import Conversation, Message, SessionLocal

        session_id = f"{test_session_id}_legacy_insert"
        client.post(
            "/api/messages",
            json={"session_id": session_id, "content": "Conversation seed"},
            params={"auto_embed": "false"},
        )
        db = SessionLocal()
        try:
            conversation = db.query(Conversation).filter(
                Conversation.session_id == session_id
            ).one()
            message = Message(
                conversation_id=conversation.id,
                role="assistant",
                content="Inserted through a legacy code path",
                message_type="text",
            )
            db.add(message)
            db.commit()
            db.refresh(message)
            message_id = str(message.id)
        finally:
            db.close()

        history = client.get(f"/api/messages/{message_id}/revisions")
        assert history.status_code == 200
        data = history.json()
        assert data["current_revision_id"]
        assert len(data["revisions"]) == 1
        assert data["revisions"][0]["content"] == "Inserted through a legacy code path"
        assert data["revisions"][0]["save_kind"] == "initial"

    def test_derived_rows_record_the_revisions_they_describe(
        self, client, test_session_id
    ):
        from sqlalchemy import text
        from models import Classification, KBEdge, SessionLocal

        first = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_derived_revision",
                "content": "First classified note",
            },
            params={"auto_embed": "false"},
        ).json()
        second = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_derived_revision",
                "content": "Second related note",
            },
            params={"auto_embed": "false"},
        ).json()

        db = SessionLocal()
        try:
            classification = Classification(
                message_id=first["message_id"], intent="test", confidence=90
            )
            edge = KBEdge(
                source_id=first["message_id"],
                target_id=second["message_id"],
                semantic_weight=0.5,
                shared_tag_weight=0,
                conversation_weight=0,
                weight=0.5,
            )
            db.add_all([classification, edge])
            db.commit()

            classification_revision = db.execute(
                text("SELECT revision_id FROM classifications WHERE id = :id"),
                {"id": classification.id},
            ).scalar_one()
            edge_revisions = db.execute(
                text(
                    "SELECT source_revision_id, target_revision_id "
                    "FROM kb_edge WHERE id = :id"
                ),
                {"id": edge.id},
            ).one()
        finally:
            db.close()

        assert str(classification_revision) == first["revision_id"]
        assert str(edge_revisions.source_revision_id) == first["revision_id"]
        assert str(edge_revisions.target_revision_id) == second["revision_id"]


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
