# api/routes/bulk_import.py

import asyncio
import json
import os
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from apps.classifier import classify_text
from apps.dynamic_clustering import auto_cluster_update
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from models import Classification, ClassificationTag, Conversation, Message, get_db
from pydantic import BaseModel
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/bulk-import", tags=["bulk-import"])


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
                all_user_messages.extend([msg["content"] for msg in conv_messages])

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
            # Create conversation for this bulk import
            from models import SessionLocal

            db = SessionLocal()

            conversation = Conversation(
                session_id=session_id,
                title=f"Bulk Import - {len(files)} files",
                meta={
                    "import_job_id": job_id,
                    "file_count": len(files),
                    "auto_tag": auto_tag,
                    "cluster": cluster,
                },
            )
            db.add(conversation)
            db.commit()
            db.refresh(conversation)

            # Process each file
            all_message_ids = []
            for file_idx, file in enumerate(files):
                try:
                    message_ids = await self._process_single_file(
                        file,
                        conversation.id,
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

            # Now do classification for all messages in batch
            if auto_tag and all_message_ids:
                print(
                    f"🏷️ Starting classification for {len(all_message_ids)} messages..."
                )
                classification_errors = 0

                for msg_id, content in all_message_ids:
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

            # Finalize job
            job.status = "completed" if job.progress["errors"] == 0 else "partial"
            job.completed_at = datetime.utcnow()
            job.results = {
                "conversation_id": str(conversation.id),
                "session_id": session_id,
                "files_processed": job.progress["processed"],
                "files_failed": job.progress["errors"],
                "total_messages": job.progress.get("total_messages", 0),
            }

            # Trigger clustering if requested and we processed files successfully
            if cluster and job.progress["processed"] > 0:
                try:
                    print(
                        f"🧠 Triggering clustering for {job.progress['processed']} new messages..."
                    )
                    await auto_cluster_update()
                    job.results["clustering_triggered"] = True
                    print("✅ Clustering update completed")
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

    async def _process_single_file(
        self,
        file: UploadFile,
        conversation_id: uuid.UUID,
        job: BulkImportStatus,
        db: Session,
        auto_tag: bool,
    ):
        """Process a single file and extract messages"""

        # Read file content
        content = await file.read()

        # Check file size
        if len(content) > self.processor.max_file_size:
            raise ValueError(
                f"File {file.filename} too large (>{self.processor.max_file_size/1024/1024}MB)"
            )

        # Decode content
        try:
            content_str = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"File {file.filename} is not valid UTF-8 text")

        # Process based on file extension
        file_ext = Path(file.filename or "").suffix.lower()

        if file_ext in [".md", ".txt"]:
            messages = await self.processor.process_markdown_file(
                content_str, file.filename
            )
        elif file_ext == ".json":
            messages = await self.processor.process_chatgpt_json(
                content_str, file.filename
            )
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")

        # Store messages in database
        stored_message_data = []
        for msg_data in messages:
            try:
                # Create message
                db_message = Message(
                    conversation_id=conversation_id,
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

                # Store message ID and content for later classification
                stored_message_data.append((str(db_message.id), msg_data["content"]))

            except Exception as e:
                # Log error but continue with other messages
                job.error_log.append(
                    f"Failed to store message from {file.filename}: {str(e)}"
                )
                continue

        # Update job progress
        job.progress["total_messages"] = job.progress.get("total_messages", 0) + len(
            stored_message_data
        )

        print(
            f"✅ Processed {file.filename}: {len(stored_message_data)} messages stored"
        )

        # Commit all changes
        db.commit()

        return stored_message_data  # Return for batch classification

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
                    confidence=classification_data.get("confidence"),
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

    # Create processing job
    job_id = bulk_manager.create_job(len(processed_files))

    # Start background processing
    background_tasks.add_task(
        bulk_manager.process_files, job_id, processed_files, auto_tag, cluster
    )

    return BulkImportResponse(
        job_id=job_id,
        status="processing",
        message=f"Bulk import started for {len(processed_files)} files",
        timestamp=datetime.utcnow(),
        estimated_processing_time=f"{len(processed_files) * 2}-{len(processed_files) * 5} seconds",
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


@router.post("/chatgpt-json")
async def import_chatgpt_json(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    auto_tag: bool = Form(True),
    cluster: bool = Form(True),
):
    """
    Import ChatGPT conversations.json - Intelligenter Parser
    """

    if not file.filename or not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="Must upload a JSON file")

    # Create job
    job_id = bulk_manager.create_job(1)
    session_id = f"chatgpt_json_{job_id}"

    async def process_json_smart():
        """Background processing with smart parser"""

        job = bulk_manager.get_job_status(job_id)
        if not job:
            return

        try:
            from apps.chatgpt_json_parser import SmartChatGPTJSONParser

            parser = SmartChatGPTJSONParser()

            # Process file
            result = await parser.parse_json_file(file, session_id)

            if result["success"]:
                job.status = "completed"
                job.progress["processed"] = 1
                job.progress["total"] = 1
                job.results = {
                    "session_id": result["session_id"],
                    "conversations_processed": result["total_conversations"],
                    "messages_extracted": result["total_messages"],
                    "file_size_mb": result["file_size_mb"],
                    "chatgpt_json_import": True,
                    "errors": len(result["errors"]),
                }

                print(
                    f"🎉 JSON import completed: {result['total_conversations']} conversations"
                )

                # Clustering
                if cluster and result["total_conversations"] > 0:
                    try:
                        await auto_cluster_update()
                        job.results["clustering_triggered"] = True
                    except Exception as e:
                        job.error_log.append(f"Clustering failed: {str(e)}")

            else:
                job.status = "failed"
                job.error_log.append(
                    f"Import failed: {result.get('error', 'Unknown error')}"
                )

            job.completed_at = datetime.utcnow()

        except Exception as e:
            job.status = "failed"
            job.error_log.append(f"Processing error: {str(e)}")
            job.completed_at = datetime.utcnow()

    background_tasks.add_task(process_json_smart)

    return {
        "job_id": job_id,
        "status": "processing",
        "message": f"Smart ChatGPT JSON import started for {file.filename}",
        "session_id": session_id,
        "timestamp": datetime.utcnow(),
    }


@router.post("/chatgpt-json-fixed")
async def import_chatgpt_json_fixed(
    background_tasks: BackgroundTasks, file: UploadFile = File(...)
):
    """Fixed version that should work with your data"""

    if not file.filename or not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="Must upload a JSON file")

    job_id = bulk_manager.create_job(1)
    session_id = f"chatgpt_fixed_{job_id}"

    async def process_fixed():
        job = bulk_manager.get_job_status(job_id)
        if not job:
            return

        try:
            from apps.chatgpt_parser import FixedChatGPTJSONParser

            parser = FixedChatGPTJSONParser()
            result = await parser.parse_json_file(file, session_id)

            job.results = result
            job.status = "completed" if result["success"] else "failed"
            if not result["success"]:
                job.error_log.append(result.get("error", "Unknown error"))
            job.completed_at = datetime.utcnow()

        except Exception as e:
            job.status = "failed"
            job.error_log.append(f"Fixed processing error: {str(e)}")
            job.completed_at = datetime.utcnow()
            print(f"❌ Fixed process exception: {e}")

    background_tasks.add_task(process_fixed)

    return {
        "job_id": job_id,
        "status": "processing",
        "message": "Fixed ChatGPT JSON import started",
        "session_id": session_id,
    }
