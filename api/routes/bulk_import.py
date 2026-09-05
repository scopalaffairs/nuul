# api/routes/bulk_import.py

import asyncio
import json
import os
import tempfile
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from pydoc import text
from typing import Any, Dict, List, Optional

from apps.classifier import classify_text
from apps.llm_export_parser import parse_llm_export

# Clustering imports - pgvector primary, qdrant fallback
def get_clustering_imports():
    from apps.simple_fast_clustering import cluster_with_pgvector
    from apps.dynamic_clustering import auto_cluster_update
    return cluster_with_pgvector, auto_cluster_update
from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from models import Classification, ClassificationTag, Conversation, Message, get_db
from pydantic import BaseModel
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/bulk-import")

# Inline classification cap per import job; the rest can be classified
# afterwards via POST /api/bulk-import/classify-bulk/{session_prefix}
MAX_INLINE_CLASSIFICATIONS = 200


# Schemas
class BulkImportResponse(BaseModel):
    job_id: str
    status: str
    message: str
    timestamp: datetime
    estimated_processing_time: Optional[str] = None


class BulkImportStatus(BaseModel):
    job_id: str
    status: str  # "processing", "completed", "failed", "partial"
    progress: Dict[str, int]  # {"processed": 10, "total": 50, "errors": 2}
    results: Dict[str, Any] = {}
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_log: List[str] = []

    class Config:
        arbitrary_types_allowed = True


class FileProcessor:
    """Handles different file types for bulk import"""

    def __init__(self):
        self.supported_extensions = {".md", ".txt", ".json"}
        self.max_file_size = 100 * 1024 * 1024  # 100MB
        # LLM exports (ChatGPT/Claude conversations.json) can be much larger
        self.max_json_file_size = 512 * 1024 * 1024  # 512MB

    def max_size_for(self, filename: str) -> int:
        if Path(filename or "").suffix.lower() == ".json":
            return self.max_json_file_size
        return self.max_file_size

    async def process_markdown_file(self, content: str, filename: str) -> List[Dict]:
        """Process markdown files - ONE message per file (not split)"""

        messages = []

        if content.strip() and len(content.strip()) > 20:
            # Store entire file content as single message
            messages.append(
                {
                    "content": content.strip(),
                    "source_file": filename,
                    "extracted_at": datetime.utcnow().isoformat(),
                    "file_type": "markdown",
                }
            )

        return messages

    def _split_markdown_content(self, content: str) -> List[str]:
        """Split markdown into meaningful sections"""

        # Split by headers first
        lines = content.split("\n")
        sections = []
        current_section = []

        for line in lines:
            if line.startswith("#") and current_section:
                # New header found, save current section
                sections.append("\n".join(current_section))
                current_section = [line]
            else:
                current_section.append(line)

        # Add last section
        if current_section:
            sections.append("\n".join(current_section))

        # If no headers, split by double line breaks
        if len(sections) <= 1:
            sections = content.split("\n\n")

        # Filter out very short sections
        return [s for s in sections if len(s.strip()) > 50]

    async def process_chatgpt_json(self, content: str, filename: str) -> List[Dict]:
        """Process ChatGPT conversation exports - ONE message per conversation file"""

        messages = []

        try:
            data = json.loads(content)

            # Extract all user messages from the conversation and combine them
            all_user_messages = []

            # Handle different ChatGPT export formats
            conversations = []
            if isinstance(data, list):
                conversations = data
            elif isinstance(data, dict):
                if "conversations" in data:
                    conversations = data["conversations"]
                elif "messages" in data:
                    conversations = [data]
                else:
                    conversations = [data]

            # Extract all user messages from all conversations
            for conv_idx, conversation in enumerate(conversations):
                conv_messages = self._extract_chatgpt_messages(
                    conversation, filename, conv_idx
                )
                # _extract_chatgpt_messages returns plain content strings
                all_user_messages.extend(conv_messages)

            # Combine all user messages into ONE message
            if all_user_messages:
                combined_content = "\n\n---\n\n".join(all_user_messages)
                messages.append(
                    {
                        "content": combined_content,
                        "source_file": filename,
                        "extracted_at": datetime.utcnow().isoformat(),
                        "file_type": "chatgpt_export",
                        "conversation_count": len(conversations),
                        "user_message_count": len(all_user_messages),
                    }
                )

        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in {filename}: {str(e)}")
        except Exception as e:
            raise ValueError(f"Error processing ChatGPT file {filename}: {str(e)}")

        return messages

    def _extract_chatgpt_messages(
        self, conversation: Dict, filename: str, conv_idx: int
    ) -> List[str]:
        """Extract user message content from a single ChatGPT conversation"""

        user_contents = []

        # Try different message formats
        message_sources = [
            conversation.get("messages", []),
            conversation.get("conversation", {}).get("messages", []),
            conversation.get("data", []),
        ]

        for msg_list in message_sources:
            if msg_list:
                for message in msg_list:
                    # Extract user messages only
                    if self._is_user_message(message):
                        content = self._extract_message_content(message)

                        if content and len(content.strip()) > 10:
                            user_contents.append(content.strip())
                break  # Found messages, don't check other sources

        return user_contents

    def _is_user_message(self, message: Dict) -> bool:
        """Check if message is from user (not assistant)"""

        role = message.get("role", "").lower()
        author = message.get("author", {})

        if isinstance(author, dict):
            author_role = author.get("role", "").lower()
        else:
            author_role = str(author).lower()

        return role in ["user", "human"] or author_role in ["user", "human"]

    def _extract_message_content(self, message: Dict) -> str:
        """Extract text content from various ChatGPT message formats"""

        # Try different content locations
        content_sources = [
            message.get("content"),
            message.get("text"),
            message.get("message"),
            message.get("content", {}).get("parts", []),
        ]

        for content in content_sources:
            if isinstance(content, str) and content.strip():
                return content.strip()
            elif isinstance(content, list) and content:
                # Join list parts (some exports split content)
                text_parts = [str(part) for part in content if part]
                if text_parts:
                    return " ".join(text_parts)

        return ""


class BulkImportManager:
    """Manages bulk import jobs and processing"""

    def __init__(self):
        self.processor = FileProcessor()
        self.jobs: Dict[str, BulkImportStatus] = {}
        # Strong references to in-flight create_job_from_path background
        # tasks. asyncio.create_task() only stores a WEAK reference on the
        # event loop — if nothing else holds the Task object, it can be
        # garbage-collected mid-execution, silently leaving a job stuck at
        # "processing" forever. See:
        # https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task
        self._background_tasks: set = set()

    def create_job(self, file_count: int) -> str:
        """Create a new bulk import job"""

        job_id = str(uuid.uuid4())

        self.jobs[job_id] = BulkImportStatus(
            job_id=job_id,
            status="processing",
            progress={"processed": 0, "total": file_count, "errors": 0},
            results={},
            started_at=datetime.utcnow(),
            error_log=[],
        )

        return job_id

    def create_job_from_path(
        self, job_id: str, upload_type: str, file_path: str, metadata: dict
    ) -> None:
        """Entry point for tus-based uploads (api/routes/uploads.py).

        Mirrors the job shape `create_job` creates, but starts from a file
        already on disk instead of buffered UploadFile objects, and uses the
        caller-supplied job_id (== the tus upload_id) instead of generating
        one, so status polling and the replay endpoint can address it.
        """
        self.jobs[job_id] = BulkImportStatus(
            job_id=job_id,
            status="processing",
            progress={"processed": 0, "total": 1, "errors": 0},
            results={},
            started_at=datetime.utcnow(),
            error_log=[],
        )
        task = asyncio.create_task(
            self._process_streamed_file(job_id, upload_type, file_path, metadata)
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _process_streamed_file(
        self, job_id: str, upload_type: str, file_path: str, metadata: dict
    ) -> None:
        """Dispatches a tus-uploaded file (already fully written to disk by
        tusd) to the real adapter for its upload_type.

        `chatgpt_production` streams via ProductionChatGPTParser (Task 5).
        `bulk_import` streams via `_process_file_content_from_path` (Task 6),
        which delegates to the same `_process_file_content` /
        `_store_messages` chain the multi-file upload route uses. `media`
        streams via `MediaService.ingest_file_from_path` (Task 7), then
        persists via `routes.media.persist_media_result` — the same
        dedup-aware DB-write helper `upload_media` uses — so a tus-uploaded
        media file is reachable via `/api/media/render/{sha256}` exactly like
        one uploaded through the direct route (fix round 1: the first cut of
        this branch called `ingest_file_from_path` and discarded the result,
        leaving the file on disk with no DB row). The final `else` is a
        defensive fallback that is unreachable in practice — Task 2's
        pre-create hook already restricts upload_type to
        {"chatgpt_production", "bulk_import", "media"} — kept rather than
        removed.
        """
        try:
            if upload_type == "chatgpt_production":
                from apps.chatgpt_parser import ProductionChatGPTParser

                auto_classify_raw = metadata.get("auto_classify", True)
                if isinstance(auto_classify_raw, str):
                    auto_classify = auto_classify_raw.strip().lower() not in (
                        "false",
                        "0",
                        "",
                    )
                else:
                    auto_classify = bool(auto_classify_raw)

                async with ProductionChatGPTParser(
                    enable_classification=auto_classify
                ) as parser:
                    async for event in parser.parse_conversations_production(
                        file_path, job_id, auto_classify=auto_classify
                    ):
                        phase = event.get("phase")
                        if phase == "completed":
                            self.jobs[job_id].status = "completed"
                            self.jobs[job_id].progress["conversations_imported"] = (
                                event["metrics"]["conversations_processed"]
                            )
                            # One file per tus job — same as the bulk_import and
                            # media branches below. Without this the frontend's
                            # completion toast, which formats from `processed`,
                            # reports "0 Dateien erfolgreich importiert" on a
                            # fully successful ChatGPT import.
                            self.jobs[job_id].progress["processed"] = 1
                            self.jobs[job_id].completed_at = datetime.utcnow()
                        elif phase == "error":
                            self.jobs[job_id].status = "failed"
                            self.jobs[job_id].progress["errors"] = 1
                            self.jobs[job_id].error_log.append(
                                event.get("error", "Unknown error")
                            )
                            self.jobs[job_id].completed_at = datetime.utcnow()
            elif upload_type == "bulk_import":
                from models import SessionLocal

                db = SessionLocal()
                try:
                    job = self.jobs[job_id]
                    filename = metadata.get("original_filename", "upload")
                    await self._process_file_content_from_path(file_path, filename, job, db)
                    self.jobs[job_id].status = "completed"
                    self.jobs[job_id].progress["processed"] = 1
                    self.jobs[job_id].completed_at = datetime.utcnow()
                finally:
                    db.close()
            elif upload_type == "media":
                from routes.media import media_service, persist_media_result
                from models import SessionLocal
                from uuid import uuid4

                db = SessionLocal()
                try:
                    filename = metadata.get("original_filename", "upload")
                    mime_type = metadata.get("mime_type", "application/octet-stream")
                    result = await media_service.ingest_file_from_path(
                        file_path=file_path,
                        filename=filename,
                        mime_type=mime_type,
                        owner_id=uuid4(),
                        visibility=metadata.get("visibility", "private"),
                    )
                    response = persist_media_result(db, result, filename)
                    self.jobs[job_id].status = "completed"
                    self.jobs[job_id].progress["processed"] = 1
                    self.jobs[job_id].results["media_id"] = response["media_id"]
                    self.jobs[job_id].results["url"] = response["url"]
                    self.jobs[job_id].completed_at = datetime.utcnow()
                finally:
                    db.close()
            else:
                # Unreachable in practice — Task 2's pre-create hook already
                # restricts upload_type to {"chatgpt_production",
                # "bulk_import", "media"}. Kept as a defensive fallback
                # rather than removed.
                self.jobs[job_id].status = "completed"
                self.jobs[job_id].progress["processed"] = 1
                self.jobs[job_id].completed_at = datetime.utcnow()
        except Exception as exc:
            self.jobs[job_id].status = "failed"
            self.jobs[job_id].progress["errors"] = 1
            self.jobs[job_id].error_log.append(str(exc))
            self.jobs[job_id].completed_at = datetime.utcnow()
            print(f"❌ Streamed import failed for job {job_id}: {exc}")
        finally:
            # tusd already wrote this file to the shared /tus_uploads volume;
            # once the job has reached completed/failed there is nothing
            # left that needs it on disk, and leaving it there would grow
            # the volume unbounded between tusd's 24h expiry sweeps. The
            # manual replay endpoint (routes/uploads.py) only covers the
            # case where post-finish never reached the API at all (crash
            # before this method started) — by the time we get here that
            # scenario has already passed, so deleting is safe.
            try:
                os.remove(file_path)
            except FileNotFoundError:
                pass

    async def process_preloaded_files(
        self,
        job_id: str,
        file_data: List[Dict],  # [{"filename": str, "content": bytes}]
        auto_tag: bool = True,
        cluster: bool = True,
    ):
        """Process multiple files from pre-read content (safe for background tasks)"""

        if job_id not in self.jobs:
            return

        job = self.jobs[job_id]

        try:
            from models import SessionLocal

            db = SessionLocal()

            all_message_ids = []
            for item in file_data:
                try:
                    message_ids = await self._process_file_content(
                        item["filename"],
                        item["content"],
                        job,
                        db,
                    )
                    all_message_ids.extend(message_ids)
                    job.progress["processed"] += 1
                except Exception as e:
                    job.progress["errors"] += 1
                    job.error_log.append(f"File {item['filename']}: {str(e)}")
                    print(f"❌ Error processing {item['filename']}: {e}")
                    continue

            # Batch classification (capped: huge LLM imports are classified
            # later via POST /api/bulk-import/classify-bulk/llm_import)
            if auto_tag and all_message_ids:
                to_classify = all_message_ids[:MAX_INLINE_CLASSIFICATIONS]
                skipped = len(all_message_ids) - len(to_classify)
                print(f"🏷️ Starting classification for {len(to_classify)} messages...")
                classification_errors = 0
                for msg_id, content in to_classify:
                    try:
                        await self._classify_message(msg_id, content)
                    except Exception as e:
                        classification_errors += 1
                        job.error_log.append(f"Classification failed for message {msg_id}: {str(e)}")
                if classification_errors > 0:
                    job.results["classification_errors"] = classification_errors
                if skipped > 0:
                    job.results["classification_skipped"] = skipped
                    job.results["classification_hint"] = (
                        "Use POST /api/bulk-import/classify-bulk/llm_import to classify the rest"
                    )

            # Finalize (update, don't replace — detected_formats etc. live here)
            job.status = "completed" if job.progress["errors"] == 0 else "partial"
            job.completed_at = datetime.utcnow()
            job.results.update({
                "files_processed": job.progress["processed"],
                "files_failed": job.progress["errors"],
                "total_messages": job.progress.get("total_messages", 0),
            })

            # Clustering
            if cluster and job.progress["processed"] > 0:
                try:
                    cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                    try:
                        result = await cluster_with_pgvector()
                        job.results["clustering_triggered"] = True
                        job.results["clustering_method"] = "pgvector"
                        job.results["clusters_created"] = result.get("cluster_count", 0)
                    except Exception:
                        await auto_cluster_update()
                        job.results["clustering_triggered"] = True
                        job.results["clustering_method"] = "qdrant_fallback"
                except Exception as e:
                    job.error_log.append(f"Clustering failed: {str(e)}")
                    job.results["clustering_error"] = str(e)

            db.close()

        except Exception as e:
            job.status = "failed"
            job.completed_at = datetime.utcnow()
            job.error_log.append(f"Job failed: {str(e)}")
            print(f"❌ Bulk import job {job_id} failed: {e}")

    async def process_files(
        self,
        job_id: str,
        files: List[UploadFile],
        auto_tag: bool = True,
        cluster: bool = True,
    ):
        """Process multiple files asynchronously"""

        if job_id not in self.jobs:
            return

        job = self.jobs[job_id]
        session_id = f"bulk_import_{job_id}"

        try:
            from models import SessionLocal

            db = SessionLocal()

            # Process each file - each will create its own conversation
            all_message_ids = []
            for file_idx, file in enumerate(files):
                try:
                    message_ids = await self._process_single_file(
                        file,
                        job,
                        db,
                        auto_tag=False,  # Don't classify during processing
                    )
                    all_message_ids.extend(message_ids)

                    job.progress["processed"] += 1

                except Exception as e:
                    job.progress["errors"] += 1
                    job.error_log.append(f"File {file.filename}: {str(e)}")
                    print(f"❌ Error processing {file.filename}: {e}")
                    continue  # Skip file, continue with others

            # Now do classification for all messages in batch (capped)
            if auto_tag and all_message_ids:
                to_classify = all_message_ids[:MAX_INLINE_CLASSIFICATIONS]
                skipped = len(all_message_ids) - len(to_classify)
                print(
                    f"🏷️ Starting classification for {len(to_classify)} messages..."
                )
                classification_errors = 0

                for msg_id, content in to_classify:
                    try:
                        await self._classify_message(msg_id, content)
                    except Exception as e:
                        classification_errors += 1
                        job.error_log.append(
                            f"Classification failed for message {msg_id}: {str(e)}"
                        )

                if classification_errors > 0:
                    print(f"⚠️ {classification_errors} classification errors")
                    job.results["classification_errors"] = classification_errors
                if skipped > 0:
                    job.results["classification_skipped"] = skipped

            # Finalize job (update, don't replace — detected_formats etc. live here)
            job.status = "completed" if job.progress["errors"] == 0 else "partial"
            job.completed_at = datetime.utcnow()
            job.results.update({
                "session_id": session_id,
                "files_processed": job.progress["processed"],
                "files_failed": job.progress["errors"],
                "total_messages": job.progress.get("total_messages", 0),
                "individual_conversations_created": True,
            })

            # Trigger clustering if requested and we processed files successfully
            if cluster and job.progress["processed"] > 0:
                try:
                    print(
                        f"🧠 Triggering pgvector clustering for {job.progress['processed']} new messages..."
                    )
                    # Try pgvector clustering first, fallback to qdrant
                    cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                    try:
                        result = await cluster_with_pgvector()
                        job.results["clustering_triggered"] = True
                        job.results["clustering_method"] = "pgvector"
                        job.results["clusters_created"] = result.get("cluster_count", 0)
                        print(f"✅ pgvector clustering completed: {result.get('cluster_count', 0)} clusters")
                    except Exception as pgv_error:
                        print(f"⚠️ pgvector clustering failed: {pgv_error}, trying qdrant fallback...")
                        await auto_cluster_update()
                        job.results["clustering_triggered"] = True
                        job.results["clustering_method"] = "qdrant_fallback"
                        print("✅ Qdrant fallback clustering completed")
                except Exception as e:
                    error_msg = f"Clustering failed: {str(e)}"
                    job.error_log.append(error_msg)
                    print(f"❌ {error_msg}")
                    job.results["clustering_error"] = str(e)

            db.close()

        except Exception as e:
            job.status = "failed"
            job.completed_at = datetime.utcnow()
            job.error_log.append(f"Job failed: {str(e)}")
            print(f"❌ Bulk import job {job_id} failed: {e}")

    async def _process_file_content(
        self,
        filename: str,
        content: bytes,
        job: BulkImportStatus,
        db: Session,
    ):
        """Process a single file from pre-read bytes"""

        max_size = self.processor.max_size_for(filename)
        if len(content) > max_size:
            raise ValueError(
                f"File {filename} too large (>{max_size/1024/1024:.0f}MB)"
            )

        try:
            content_str = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"File {filename} is not valid UTF-8 text")

        file_ext = Path(filename).suffix.lower()

        if file_ext in [".md", ".txt"]:
            messages = await self.processor.process_markdown_file(content_str, filename)
        elif file_ext == ".json":
            try:
                data = json.loads(content_str)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON in {filename}: {str(e)}")

            # Auto-detect LLM conversation exports (ChatGPT / Claude) and
            # import them structure-preserving; anything else falls back to
            # the legacy flattening path.
            llm_format, conversations = parse_llm_export(data)
            if llm_format:
                return await self._store_llm_conversations(
                    filename, llm_format, conversations, job, db
                )

            messages = await self.processor.process_chatgpt_json(content_str, filename)
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")

        return await self._store_messages(filename, messages, job, db)

    async def _process_file_content_from_path(
        self, file_path: str, filename: str, job: BulkImportStatus, db: Session
    ) -> List:
        """Path-based sibling of _process_file_content for tus-delivered files.

        It reads the file in one `f.read()` — deliberately, not in chunks:
        `_process_file_content` takes `bytes`, and markdown/txt notes are not
        the RAM-peak source this plan targets (that's the multi-hundred-MB
        JSON export path, Task 5, which streams item by item in
        `apps/chatgpt_parser.py`). What this does remove is the
        double-buffering of holding both the UploadFile's internal buffer and
        a second `bytes` copy: only one copy of a small file exists here.
        """
        with open(file_path, "rb") as f:
            content = f.read()
        return await self._process_file_content(filename, content, job, db)

    async def _store_llm_conversations(
        self,
        filename: str,
        llm_format: str,
        conversations: List[Dict],
        job: BulkImportStatus,
        db: Session,
    ):
        """Store normalized LLM conversations, one Conversation row per
        exported conversation and one Message row per message (roles and
        original timestamps preserved). Returns (id, content) pairs of user
        messages for classification."""

        if not conversations:
            raise ValueError(
                f"{filename}: detected {llm_format} export but found no conversations"
            )

        user_message_data = []
        stored_messages = 0
        now = datetime.utcnow()

        for conv in conversations:
            try:
                # Idempotency guard: re-importing the same LLM export file
                # would otherwise create a brand-new conversation (fresh UUID
                # session_id) for every exported conversation, every time.
                # source_id is the exporter's stable original conversation ID
                # (e.g. ChatGPT/Claude conversation UUID) — reuse it to detect
                # a re-import, mirroring scripts/import_chatgpt_folder.py's
                # already_imported() check.
                source_id = conv.get("source_id")
                if source_id:
                    from sqlalchemy import text as sql_text

                    already_imported = db.execute(
                        sql_text(
                            "SELECT id FROM conversations "
                            "WHERE meta->>'source_conversation_id' = :sid LIMIT 1"
                        ),
                        {"sid": str(source_id)},
                    ).first()
                    if already_imported:
                        job.results["duplicates_skipped"] = (
                            job.results.get("duplicates_skipped", 0) + 1
                        )
                        continue

                db_conversation = Conversation(
                    session_id=f"llm_import_{llm_format}_{uuid.uuid4()}",
                    title=conv["title"],
                    created_at=conv.get("created_at") or now,
                    meta={
                        "source_file": filename,
                        "bulk_import": True,
                        "original_bulk_session": job.job_id,
                        "file_type": f"{llm_format}_export",
                        "llm_format": llm_format,
                        "source_conversation_id": conv.get("source_id"),
                        "message_count": len(conv["messages"]),
                    },
                )
                db.add(db_conversation)
                db.commit()
                db.refresh(db_conversation)

                for i, msg in enumerate(conv["messages"]):
                    # fallback keeps original ordering when timestamps are missing
                    created_at = msg.get("created_at") or (now + timedelta(seconds=i))
                    db_message = Message(
                        conversation_id=db_conversation.id,
                        role=msg["role"],
                        content=msg["content"],
                        message_type="llm_import",
                        created_at=created_at,
                        meta={
                            "source_file": filename,
                            "bulk_import": True,
                            "llm_format": llm_format,
                            "order": i,
                        },
                    )
                    db.add(db_message)

                db.commit()
                stored_messages += len(conv["messages"])

                # classify user messages only (assistant answers would flood
                # the classifier and skew clustering toward AI phrasing)
                for db_message in (
                    db.query(Message)
                    .filter(Message.conversation_id == db_conversation.id)
                    .filter(Message.role == "user")
                    .all()
                ):
                    user_message_data.append((str(db_message.id), db_message.content))

                job.progress["conversations_imported"] = (
                    job.progress.get("conversations_imported", 0) + 1
                )

            except Exception as e:
                db.rollback()
                job.error_log.append(
                    f"Failed to store conversation '{conv.get('title')}' from {filename}: {str(e)}"
                )
                continue

        job.progress["total_messages"] = (
            job.progress.get("total_messages", 0) + stored_messages
        )
        job.results.setdefault("detected_formats", {})[filename] = llm_format
        print(
            f"✅ Processed {filename} as {llm_format} export: "
            f"{len(conversations)} conversations, {stored_messages} messages stored"
        )
        return user_message_data

    async def _store_messages(
        self,
        filename: str,
        messages: List[Dict],
        job: BulkImportStatus,
        db: Session,
    ):
        """Store extracted messages in the database"""
        stored_message_data = []
        for msg_data in messages:
            try:
                # Idempotency guard: re-uploading the same file (markdown/txt,
                # or a whole ChatGPT export flattened to one message) would
                # otherwise create a brand-new conversation+message every time,
                # since each gets a fresh UUID session_id. An exact content
                # match means it's the same file, not new content.
                existing_message = (
                    db.query(Message)
                    .filter(Message.content == msg_data["content"])
                    .first()
                )
                if existing_message:
                    job.results["duplicates_skipped"] = (
                        job.results.get("duplicates_skipped", 0) + 1
                    )
                    continue

                individual_conversation = Conversation(
                    session_id=f"bulk_import_individual_{uuid.uuid4()}",
                    title=f"Document: {msg_data['source_file']}",
                    meta={
                        "source_file": msg_data["source_file"],
                        "bulk_import": True,
                        "original_bulk_session": job.job_id,
                        "file_type": msg_data.get("file_type", "unknown"),
                        **{k: v for k, v in msg_data.items() if k not in ["content", "source_file"]},
                    },
                )
                db.add(individual_conversation)
                db.commit()
                db.refresh(individual_conversation)

                db_message = Message(
                    conversation_id=individual_conversation.id,
                    role="user",
                    content=msg_data["content"],
                    message_type="bulk_import",
                    meta={
                        "source_file": msg_data["source_file"],
                        "bulk_import": True,
                        **{k: v for k, v in msg_data.items() if k != "content"},
                    },
                )
                db.add(db_message)
                db.commit()
                db.refresh(db_message)

                stored_message_data.append((str(db_message.id), msg_data["content"]))

            except Exception as e:
                job.error_log.append(f"Failed to store message from {filename}: {str(e)}")
                continue

        job.progress["total_messages"] = job.progress.get("total_messages", 0) + len(stored_message_data)
        db.commit()
        print(f"✅ Processed {filename}: {len(stored_message_data)} messages stored")
        return stored_message_data

    async def _process_single_file(
        self,
        file: UploadFile,
        job: BulkImportStatus,
        db: Session,
        auto_tag: bool,
    ):
        """Process a single file and extract messages"""

        content = await file.read()
        return await self._process_file_content(
            file.filename or "unknown", content, job, db
        )

    async def _classify_message(self, message_id: str, content: str):
        """Background classification for bulk imported messages"""

        try:
            print(f"🏷️ Classifying message {message_id[:8]}...")

            # Get AI classification (reuse existing system)
            classification_data = await classify_text(content)

            from models import SessionLocal

            db = SessionLocal()

            try:
                # Store classification
                classification = Classification(
                    message_id=uuid.UUID(message_id),
                    intent=classification_data.get("intent", "unknown"),
                    confidence=int(round((classification_data.get("confidence") or 0) * 100)),
                    summary=classification_data.get("summary"),
                )
                db.add(classification)
                db.commit()
                db.refresh(classification)

                # Store tags
                tags_added = 0
                for tag in classification_data.get("tags", []):
                    if tag and tag.strip() and tag != "error":
                        tag_obj = ClassificationTag(
                            classification_id=classification.id, tag=tag.strip()
                        )
                        db.add(tag_obj)
                        tags_added += 1

                db.commit()
                print(
                    f"✅ Classified message {message_id[:8]}: {classification_data.get('intent')} "
                    f"with {tags_added} tags"
                )

            except Exception as db_error:
                print(f"❌ Database error for message {message_id}: {db_error}")
                db.rollback()
                raise db_error
            finally:
                db.close()

        except Exception as e:
            print(f"❌ Classification failed for message {message_id}: {e}")
            # Don't re-raise - we want bulk import to continue even if classification fails

    def get_job_status(self, job_id: str) -> Optional[BulkImportStatus]:
        """Get status of a bulk import job"""
        return self.jobs.get(job_id)


# Global manager instance
bulk_manager = BulkImportManager()


@router.post("/upload", response_model=BulkImportResponse)
async def bulk_upload_files(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    auto_tag: bool = Form(True),
    cluster: bool = Form(True),
):
    """
    Bulk upload and process multiple files

    Supports:
    - Markdown files (.md, .txt)
    - ChatGPT conversation exports (.json)
    - ZIP archives containing the above
    """

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    # Check file limits
    if len(files) > 50:  # Reasonable limit
        raise HTTPException(status_code=400, detail="Too many files (max 50)")

    processed_files = []

    # Handle ZIP files
    for file in files:
        if file.filename and file.filename.endswith(".zip"):
            try:
                extracted_files = await extract_zip_file(file)
                processed_files.extend(extracted_files)
            except Exception as e:
                raise HTTPException(
                    status_code=400, detail=f"Error extracting ZIP: {str(e)}"
                )
        else:
            processed_files.append(file)

    # Validate file types
    processor = FileProcessor()
    for file in processed_files:
        if file.filename:
            file_ext = Path(file.filename).suffix.lower()
            if file_ext not in processor.supported_extensions:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file type: {file_ext}. Supported: {', '.join(processor.supported_extensions)}",
                )

    # Read file contents NOW (in the request context, before background task runs)
    # UploadFile streams are closed after the response is sent, so we must eager-read.
    file_data = []
    for file in processed_files:
        try:
            content = await file.read()
            file_data.append({"filename": file.filename or "unknown", "content": content})
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to read {file.filename}: {str(e)}")

    # Create processing job
    job_id = bulk_manager.create_job(len(file_data))

    # Start background processing with pre-read content
    background_tasks.add_task(
        bulk_manager.process_preloaded_files, job_id, file_data, auto_tag, cluster
    )

    return BulkImportResponse(
        job_id=job_id,
        status="processing",
        message=f"Bulk import started for {len(file_data)} files (auto-tag: {auto_tag})",
        timestamp=datetime.utcnow(),
        estimated_processing_time=f"{len(file_data) * 2}-{len(file_data) * 5} seconds",
    )


@router.get("/status/{job_id}", response_model=BulkImportStatus)
async def get_import_status(job_id: str):
    """Get status of a bulk import job"""

    job = bulk_manager.get_job_status(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return job


@router.post("/folder")
async def bulk_upload_folder(
    background_tasks: BackgroundTasks,
    folder_zip: UploadFile = File(...),
    auto_tag: bool = Form(True),
    cluster: bool = Form(True),
    file_filter: str = Form("*"),  # Glob pattern for file filtering
):
    """
    Upload and process an entire folder structure as ZIP
    
    Example curl:
    curl -X POST http://localhost:8000/api/bulk-import/folder \
         -F "folder_zip=@./knowledge-dump.zip" \
         -F "auto_tag=true" \
         -F "cluster=true" \
         -F "file_filter=*.md"
    """

    if not folder_zip.filename or not folder_zip.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="Must upload a ZIP file")

    try:
        # Extract and filter files
        extracted_files = await extract_zip_file(folder_zip, file_filter)

        if not extracted_files:
            raise HTTPException(
                status_code=400, detail="No matching files found in ZIP"
            )

        # Create and start job
        job_id = bulk_manager.create_job(len(extracted_files))

        background_tasks.add_task(
            bulk_manager.process_files, job_id, extracted_files, auto_tag, cluster
        )

        return BulkImportResponse(
            job_id=job_id,
            status="processing",
            message=f"Folder import started for {len(extracted_files)} files",
            timestamp=datetime.utcnow(),
            estimated_processing_time=f"{len(extracted_files) * 2}-{len(extracted_files) * 5} seconds",
        )

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Folder processing failed: {str(e)}"
        )


async def extract_zip_file(
    zip_file: UploadFile, file_filter: str = "*"
) -> List[UploadFile]:
    """Extract files from ZIP archive"""

    from fnmatch import fnmatch

    extracted_files = []

    # Read ZIP content
    zip_content = await zip_file.read()

    # Create temporary file
    with tempfile.NamedTemporaryFile() as temp_zip:
        temp_zip.write(zip_content)
        temp_zip.flush()

        with zipfile.ZipFile(temp_zip.name, "r") as zip_ref:
            for file_info in zip_ref.filelist:
                if file_info.is_dir():
                    continue

                filename = file_info.filename

                # Apply file filter
                if not fnmatch(filename, file_filter):
                    continue

                # Check supported extensions
                file_ext = Path(filename).suffix.lower()
                if file_ext not in FileProcessor().supported_extensions:
                    continue

                # Extract file content
                try:
                    file_content = zip_ref.read(filename)

                    # Create UploadFile-like object
                    from io import BytesIO

                    file_obj = BytesIO(file_content)
                    file_obj.name = filename

                    # Create minimal UploadFile replacement
                    class ExtractedFile:
                        def __init__(self, content: bytes, filename: str):
                            self._content = content
                            self.filename = filename

                        async def read(self) -> bytes:
                            return self._content

                    extracted_files.append(ExtractedFile(file_content, filename))

                except Exception as e:
                    print(f"⚠️ Skipping {filename}: {e}")
                    continue

    return extracted_files


@router.get("/jobs")
async def list_import_jobs():
    """List all import jobs with their status"""

    jobs = []
    for job_id, job in bulk_manager.jobs.items():
        jobs.append(
            {
                "job_id": job_id,
                "status": job.status,
                "progress": job.progress,
                "started_at": job.started_at,
                "completed_at": job.completed_at,
                "error_count": len(job.error_log),
            }
        )

    return {
        "jobs": jobs,
        "total_jobs": len(jobs),
        "active_jobs": len([j for j in jobs if j["status"] == "processing"]),
    }


@router.delete("/jobs/{job_id}")
async def cleanup_job(job_id: str):
    """Clean up completed job data"""

    if job_id not in bulk_manager.jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = bulk_manager.jobs[job_id]

    if job.status == "processing":
        raise HTTPException(status_code=400, detail="Cannot delete active job")

    del bulk_manager.jobs[job_id]

    return {"message": f"Job {job_id} cleaned up successfully"}


@router.post("/chatgpt-production")
async def import_chatgpt_production(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    enable_clustering: bool = Form(True),
    auto_classify: bool = Form(True),
):
    """
    Production-grade ChatGPT import endpoint
    Handles datasets of any size with adaptive processing
    """

    if not file.filename or not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="Must upload a JSON file")

    job_id = bulk_manager.create_job(1)
    session_id = f"chatgpt_prod_{job_id}"

    # Stream the upload to a temp file on disk in chunks — never buffer the
    # whole body in memory. parse_conversations_production takes a
    # `file_path` (streamed via ijson), not an UploadFile, so this direct
    # non-tus route and the tus post-finish path (routes/uploads.py) both
    # converge on path-based parsing.
    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as tmp:
        tmp_path = tmp.name
        while chunk := await file.read(1024 * 1024):
            tmp.write(chunk)

    async def production_process():
        """Production background processing with comprehensive error handling"""

        job = bulk_manager.get_job_status(job_id)
        if not job:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            return

        try:
            from apps.chatgpt_parser import ProductionChatGPTParser

            #: Parser mit Classification konfigurieren
            async with ProductionChatGPTParser(
                enable_classification=auto_classify
            ) as parser:

                final_result = None

                #: auto_classify Parameter durchreichen
                async for progress in parser.parse_conversations_production(
                    tmp_path, session_id, auto_classify=auto_classify
                ):

                    # Update job progress
                    if (
                        progress.get("phase") == "processing"
                        or progress.get("phase") == "streaming"
                    ):
                        if "progress_percent" in progress:
                            job.progress["processed"] = int(
                                progress["progress_percent"]
                            )
                            job.progress["total"] = 100

                    #: Classification Progress tracking
                    elif progress.get("phase") == "classification":
                        job.progress["classification_started"] = True
                        print(f"🏷️ {progress['message']}")

                    elif progress.get("phase") == "classification_completed":
                        job.progress["classification_completed"] = True
                        classification_results = progress.get(
                            "classification_results", {}
                        )
                        print(
                            f"✅ Classification: {classification_results.get('total_messages_classified', 0)} messages"
                        )

                    # Store final result
                    elif progress.get("phase") == "completed":
                        final_result = progress
                        break
                    elif progress.get("phase") == "error":
                        raise Exception(progress.get("error", "Unknown error"))

                # Finalize job
                if final_result:
                    job.status = "completed"
                    job.results = {
                        "session_id": session_id,
                        **final_result["metrics"],
                        "chatgpt_production_import": True,
                        "processing_strategy": final_result.get("strategy", "unknown"),
                        "auto_classify_enabled": auto_classify,  #
                    }

                    # Trigger clustering if enabled
                    if (
                        enable_clustering
                        and final_result["metrics"]["conversations_processed"] > 0
                    ):
                        try:
                            # Try pgvector clustering first, fallback to qdrant
                            cluster_with_pgvector, auto_cluster_update = get_clustering_imports()
                            try:
                                result = await cluster_with_pgvector()
                                job.results["clustering_triggered"] = True
                                job.results["clustering_method"] = "pgvector"
                                job.results["clusters_created"] = result.get("cluster_count", 0)
                            except Exception as pgv_error:
                                print(f"⚠️ pgvector clustering failed: {pgv_error}, trying qdrant fallback...")
                                await auto_cluster_update()
                                job.results["clustering_triggered"] = True
                                job.results["clustering_method"] = "qdrant_fallback"
                        except Exception as e:
                            job.error_log.append(f"Clustering failed: {str(e)}")
                else:
                    job.status = "failed"
                    job.error_log.append("No final result received")

                job.completed_at = datetime.utcnow()

        except Exception as e:
            job.status = "failed"
            job.error_log.append(f"Production processing error: {str(e)}")
            job.completed_at = datetime.utcnow()
            print(f"❌ Production process exception: {e}")
            import traceback

            traceback.print_exc()
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    background_tasks.add_task(production_process)

    return {
        "job_id": job_id,
        "status": "processing",
        "message": "Production ChatGPT import started with adaptive processing",
        "session_id": session_id,
        "auto_classify_enabled": auto_classify,  #
        "features": [
            "Adaptive batch processing",
            "Memory-efficient streaming",
            "Real-time progress tracking",
            "Comprehensive error handling",
            "Connection pooling",
            "Performance metrics",
            (
                "Automatic classification"
                if auto_classify
                else "Classification disabled"
            ),
        ],
    }


# Neue Route in routes/messages.py hinzufügen:


@router.post("/classify-bulk/{session_prefix}")
async def classify_bulk_session(
    session_prefix: str,
    background_tasks: BackgroundTasks,
    limit: int = Query(100, description="Maximum messages to classify"),
    force: bool = Query(False, description="Force re-classification of existing"),
):
    """
    Classify all unclassified messages for sessions with given prefix
    Perfect for ChatGPT bulk imports that missed classification
    """

    async def run_bulk_classification():
        import uuid

        from apps.classifier import classify_text
        from sqlalchemy import text

        from models import engine
        classified_count = 0
        error_count = 0

        try:
            with engine.connect() as conn:
                # Get unclassified messages
                if force:
                    # Re-classify existing
                    query = text(
                        """
                        SELECT m.id, m.content, conv.session_id
                        FROM messages m
                        JOIN conversations conv ON m.conversation_id = conv.id
                        WHERE conv.session_id LIKE :session_pattern
                          AND m.role = 'user'
                          AND LENGTH(m.content) > 20
                        ORDER BY m.created_at DESC
                        LIMIT :limit
                    """
                    )
                else:
                    # Only unclassified
                    query = text(
                        """
                        SELECT m.id, m.content, conv.session_id
                        FROM messages m
                        JOIN conversations conv ON m.conversation_id = conv.id
                        LEFT JOIN classifications c ON c.message_id = m.id
                        WHERE conv.session_id LIKE :session_pattern
                          AND m.role = 'user'
                          AND c.id IS NULL
                          AND LENGTH(m.content) > 20
                        ORDER BY m.created_at DESC
                        LIMIT :limit
                    """
                    )

                result = conn.execute(
                    query, {"session_pattern": f"{session_prefix}%", "limit": limit}
                )

                messages = result.fetchall()
                print(
                    f"🏷️ Found {len(messages)} messages to classify for '{session_prefix}'"
                )

                for i, row in enumerate(messages, 1):
                    try:
                        print(
                            f"📝 Classifying {i}/{len(messages)}: {str(row.id)[:8]} ({row.session_id})"
                        )

                        # Delete existing classification if force mode
                        if force:
                            conn.execute(
                                text(
                                    """
                                DELETE FROM classification_tags 
                                WHERE classification_id IN (
                                    SELECT id FROM classifications WHERE message_id = :msg_id
                                )
                            """
                                ),
                                {"msg_id": row.id},
                            )

                            conn.execute(
                                text(
                                    """
                                DELETE FROM classifications WHERE message_id = :msg_id
                            """
                                ),
                                {"msg_id": row.id},
                            )

                        # Get AI classification
                        classification_data = await classify_text(row.content)

                        # Store classification
                        class_id = uuid.uuid4()
                        conn.execute(
                            text(
                                """
                            INSERT INTO classifications (id, message_id, intent, confidence, summary, created_at)
                            VALUES (:id, :message_id, :intent, :confidence, :summary, NOW())
                        """
                            ),
                            {
                                "id": class_id,
                                "message_id": row.id,
                                "intent": classification_data.get("intent", "unknown"),
                                "confidence": classification_data.get("confidence", 0),
                                "summary": classification_data.get("summary", ""),
                            },
                        )

                        # Store tags
                        tag_count = 0
                        for tag in classification_data.get("tags", []):
                            if tag and tag.strip() and tag != "error":
                                conn.execute(
                                    text(
                                        """
                                    INSERT INTO classification_tags (id, classification_id, tag)
                                    VALUES (:id, :classification_id, :tag)
                                """
                                    ),
                                    {
                                        "id": uuid.uuid4(),
                                        "classification_id": class_id,
                                        "tag": tag.strip(),
                                    },
                                )
                                tag_count += 1

                        conn.commit()
                        classified_count += 1

                        intent = classification_data.get("intent", "unknown")
                        print(f"✅ {intent} + {tag_count} tags")

                        # Small delay to avoid rate limits
                        await asyncio.sleep(0.5)

                    except Exception as e:
                        error_count += 1
                        print(f"❌ Error classifying {str(row.id)[:8]}: {e}")
                        conn.rollback()
                        continue

                print(f"\n🎯 Bulk classification completed!")
                print(f"✅ Classified: {classified_count}")
                print(f"❌ Errors: {error_count}")

                # Save result for retrieval
                result_data = {
                    "session_prefix": session_prefix,
                    "classified_count": classified_count,
                    "error_count": error_count,
                    "total_processed": len(messages),
                    "timestamp": datetime.utcnow().isoformat(),
                    "force_mode": force,
                }

                with open(
                    f"/tmp/classification_result_{session_prefix}.json", "w"
                ) as f:
                    json.dump(result_data, f)

        except Exception as e:
            print(f"❌ Bulk classification failed: {e}")
            import traceback

            traceback.print_exc()

    # Start background task
    background_tasks.add_task(run_bulk_classification)

    return {
        "status": "started",
        "message": f"Bulk classification started for sessions matching '{session_prefix}'",
        "estimated_time": f"{limit * 2} seconds",
        "session_prefix": session_prefix,
        "limit": limit,
        "force_mode": force,
        "timestamp": datetime.utcnow(),
    }


@router.get("/classify-status/{session_prefix}")
async def get_classification_status(session_prefix: str):
    """Get status of bulk classification job"""

    try:
        result_file = f"/tmp/classification_result_{session_prefix}.json"

        if os.path.exists(result_file):
            with open(result_file, "r") as f:
                result = json.load(f)

            return {"status": "completed", "result": result, "found_result_file": True}
        else:
            # Check if job is still running
            return {
                "status": "running_or_not_started",
                "message": "No result file found - job may still be running",
                "found_result_file": False,
            }

    except Exception as e:
        return {"status": "error", "error": str(e), "found_result_file": False}


# Zusätzlicher Helper Endpoint:
@router.get("/unclassified-stats")
async def get_unclassified_stats():
    """Get statistics about unclassified messages"""

    try:
        from sqlalchemy import text

        from models import engine
        with engine.connect() as conn:
            # Count unclassified messages by session prefix
            stats_query = text(
                """
                SELECT 
                    CASE 
                        WHEN conv.session_id LIKE 'chatgpt_prod_%' THEN 'chatgpt_imports'
                        WHEN conv.session_id LIKE 'bulk_import_%' THEN 'bulk_imports'
                        ELSE 'regular_sessions'
                    END as session_type,
                    COUNT(*) as unclassified_count,
                    COUNT(DISTINCT conv.session_id) as session_count
                FROM messages m
                JOIN conversations conv ON m.conversation_id = conv.id
                LEFT JOIN classifications c ON c.message_id = m.id
                WHERE m.role = 'user'
                  AND c.id IS NULL
                  AND LENGTH(m.content) > 20
                GROUP BY 1
                ORDER BY unclassified_count DESC
            """
            )

            result = conn.execute(stats_query)
            stats = [
                {
                    "session_type": row.session_type,
                    "unclassified_count": row.unclassified_count,
                    "session_count": row.session_count,
                }
                for row in result
            ]

            # Total stats
            total_query = text(
                """
                SELECT 
                    COUNT(*) as total_unclassified,
                    COUNT(DISTINCT conv.session_id) as affected_sessions
                FROM messages m
                JOIN conversations conv ON m.conversation_id = conv.id
                LEFT JOIN classifications c ON c.message_id = m.id
                WHERE m.role = 'user'
                  AND c.id IS NULL
                  AND LENGTH(m.content) > 20
            """
            )

            total_result = conn.execute(total_query).fetchone()

            return {
                "total_unclassified": total_result.total_unclassified,
                "affected_sessions": total_result.affected_sessions,
                "by_type": stats,
                "timestamp": datetime.utcnow(),
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats error: {str(e)}")
