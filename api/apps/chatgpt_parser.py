import json
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import asyncpg
from fastapi import UploadFile


class SmartChatGPTJSONParser:
    """
    Intelligenter ChatGPT JSON Parser
    Ignoriert das komplexe Mapping und extrahiert Messages direkt
    """

    def __init__(self, db_url: str = "postgresql://agent:secret@postgres:5432/agentic"):
        self.db_url = db_url

    async def parse_json_file(self, json_file: UploadFile, session_id: str) -> Dict:
        """
        Parse ChatGPT conversations.json mit intelligentem Ansatz
        """

        print(f"🚀 Starting ChatGPT JSON import for {json_file.filename}")

        # Read and parse JSON
        json_content = await json_file.read()
        json_text = json_content.decode("utf-8", errors="ignore")

        file_size_mb = len(json_content) / 1024 / 1024
        print(f"📊 File size: {file_size_mb:.1f}MB")

        try:
            data = json.loads(json_text)
        except json.JSONDecodeError as e:
            return {
                "success": False,
                "error": f"Invalid JSON: {str(e)}",
                "total_conversations": 0,
                "total_messages": 0,
            }

        print("🔍 Analyzing JSON structure...")

        # Intelligente Extraktion aller Conversations
        conversations = self._extract_all_conversations(data)

        print(f"💬 Found {len(conversations)} conversations")

        if len(conversations) == 0:
            return {
                "success": False,
                "error": "No conversations found in JSON",
                "total_conversations": 0,
                "total_messages": 0,
            }

        # Setup database
        db_pool = await asyncpg.create_pool(self.db_url)

        try:
            total_messages = 0
            processed_conversations = 0
            errors = []

            for i, conv_data in enumerate(conversations):
                try:
                    # Parse und store conversation
                    result = await self._process_conversation(
                        conv_data, session_id, i, db_pool
                    )

                    if result["success"]:
                        total_messages += result["message_count"]
                        processed_conversations += 1
                    else:
                        errors.append(f"Conversation {i + 1}: {result['error']}")

                    # Progress
                    if i % 10 == 0 or i == len(conversations) - 1:
                        progress = ((i + 1) / len(conversations)) * 100
                        print(
                            f"📈 Progress: {progress:.1f}% ({i + 1}/{len(conversations)}) - Messages: {total_messages}"
                        )

                except Exception as e:
                    errors.append(f"Conversation {i + 1}: {str(e)}")
                    continue

            print(f"✅ Import completed!")
            print(
                f"📊 Results: {processed_conversations} conversations, {total_messages} messages"
            )

            return {
                "success": True,
                "session_id": session_id,
                "total_conversations": processed_conversations,
                "total_messages": total_messages,
                "errors": errors,
                "file_size_mb": file_size_mb,
            }

        finally:
            await db_pool.close()

    def _extract_all_conversations(self, data: Any) -> List[Dict]:
        """
        Intelligente Extraktion aller Conversations - umgeht Mapping-Chaos
        """

        conversations = []

        # Fall 1: Direct array of conversations
        if isinstance(data, list):
            conversations.extend(data)

        # Fall 2: Object mit conversations array
        elif isinstance(data, dict):

            # Standard ChatGPT export structure
            if "conversations" in data:
                conversations.extend(data["conversations"])

            # Einzelne conversation
            elif "mapping" in data and "title" in data:
                conversations.append(data)

            # Object mit conversation keys
            else:
                for key, value in data.items():
                    if isinstance(value, dict) and (
                        "mapping" in value or "messages" in value
                    ):
                        conversations.append(value)
                    elif isinstance(value, list):
                        conversations.extend(value)

        print(f"🔍 Extracted {len(conversations)} raw conversations")
        return conversations

    async def _process_conversation(
        self, conv_data: Dict, session_id: str, index: int, db_pool
    ) -> Dict:
        """
        Process einzelne conversation - mehrere Strategien
        """

        try:
            # Extrahiere Messages mit verschiedenen Strategien
            messages = []

            # Strategie 1: Direkte messages array
            if "messages" in conv_data:
                messages = self._extract_from_messages_array(conv_data["messages"])

            # Strategie 2: Mapping structure (das komplexe Zeug)
            elif "mapping" in conv_data:
                messages = self._extract_from_mapping(conv_data["mapping"])

            # Strategie 3: Root level suche
            else:
                messages = self._extract_from_any_structure(conv_data)

            if not messages:
                return {
                    "success": False,
                    "error": "No messages found",
                    "message_count": 0,
                }

            # Clean messages
            clean_messages = self._clean_messages(messages)

            if not clean_messages:
                return {
                    "success": False,
                    "error": "No valid messages after cleaning",
                    "message_count": 0,
                }

            # Get title
            title = self._extract_title(conv_data, index)

            # Store in database
            stored_count = await self._store_conversation_db(
                title, clean_messages, session_id, index, db_pool
            )

            return {"success": True, "message_count": stored_count, "title": title}

        except Exception as e:
            return {"success": False, "error": str(e), "message_count": 0}

    def _extract_from_messages_array(self, messages_array: List) -> List[Dict]:
        """Extraktion aus direkter messages array"""

        extracted = []

        for msg in messages_array:
            if not isinstance(msg, dict):
                continue

            # Get role
            role = msg.get("role", msg.get("author", {}).get("role", "")).lower()
            if role not in ["user", "assistant", "system"]:
                continue

            # Get content
            content = self._extract_message_content(msg)
            if content:
                extracted.append(
                    {
                        "role": role,
                        "content": content,
                        "timestamp": msg.get("create_time", msg.get("timestamp", 0)),
                    }
                )

        return extracted

    def _extract_from_mapping(self, mapping: Dict) -> List[Dict]:
        """Extraktion aus mapping structure - VEREINFACHT"""

        extracted = []

        # Einfach durch alle mapping nodes gehen
        for node_id, node in mapping.items():
            if not isinstance(node, dict):
                continue

            # Hat diese node eine message?
            if "message" in node and node["message"]:
                msg = node["message"]

                # Get author info
                author = msg.get("author", {})
                role = (
                    author.get("role", "").lower()
                    if isinstance(author, dict)
                    else str(author).lower()
                )

                if role in ["user", "assistant", "system"]:
                    # Get content
                    content = self._extract_message_content(msg)
                    if content:
                        extracted.append(
                            {
                                "role": role,
                                "content": content,
                                "timestamp": msg.get("create_time", 0),
                                "node_id": node_id,
                            }
                        )

        # Sort by timestamp
        extracted.sort(key=lambda x: x.get("timestamp", 0))

        return extracted

    def _extract_from_any_structure(self, data: Any) -> List[Dict]:
        """Fallback: Durchsuche jede Struktur nach messages"""

        messages = []

        def recursive_search(obj, path=""):
            if isinstance(obj, dict):
                # Direct message check
                if "role" in obj and "content" in obj:
                    role = obj.get("role", "").lower()
                    if role in ["user", "assistant", "system"]:
                        content = self._extract_message_content(obj)
                        if content:
                            messages.append(
                                {
                                    "role": role,
                                    "content": content,
                                    "timestamp": obj.get(
                                        "create_time", obj.get("timestamp", 0)
                                    ),
                                    "path": path,
                                }
                            )

                # Recurse into dict
                for key, value in obj.items():
                    recursive_search(value, f"{path}.{key}")

            elif isinstance(obj, list):
                # Recurse into list
                for i, item in enumerate(obj):
                    recursive_search(item, f"{path}[{i}]")

        recursive_search(data)

        # Sort by timestamp
        messages.sort(key=lambda x: x.get("timestamp", 0))

        return messages

    def _extract_message_content(self, msg: Dict) -> str:
        """Extract content aus verschiedenen message formaten"""

        # Try different content locations
        content_sources = [
            msg.get("content"),
            msg.get("text"),
            msg.get("message"),
            (
                msg.get("content", {}).get("parts")
                if isinstance(msg.get("content"), dict)
                else None
            ),
        ]

        for content in content_sources:
            if isinstance(content, str) and content.strip():
                return content.strip()
            elif isinstance(content, list) and content:
                # Join parts
                text_parts = []
                for part in content:
                    if isinstance(part, str) and part.strip():
                        text_parts.append(part.strip())
                if text_parts:
                    return "\n".join(text_parts)

        return ""

    def _clean_messages(self, messages: List[Dict]) -> List[Dict]:
        """Clean und validate messages"""

        cleaned = []
        seen_content = set()

        for msg in messages:
            content = msg.get("content", "").strip()
            role = msg.get("role", "").lower()

            # Skip empty or invalid
            if not content or len(content) < 5 or role not in ["user", "assistant"]:
                continue

            # Skip duplicates
            content_hash = hash(content[:100])
            if content_hash in seen_content:
                continue
            seen_content.add(content_hash)

            # Clean content
            content = re.sub(r"\n{3,}", "\n\n", content)  # Max 2 newlines
            content = re.sub(r"[ \t]+", " ", content)  # Normalize whitespace

            cleaned.append({"role": role, "content": content, "order": len(cleaned)})

        return cleaned

    def _extract_title(self, conv_data: Dict, index: int) -> str:
        """Extract conversation title"""

        # Try different title sources
        title_sources = [
            conv_data.get("title"),
            conv_data.get("name"),
            conv_data.get("conversation_title"),
            (
                conv_data.get("metadata", {}).get("title")
                if isinstance(conv_data.get("metadata"), dict)
                else None
            ),
        ]

        for title in title_sources:
            if isinstance(title, str) and title.strip():
                # Clean title
                clean_title = re.sub(r"[^\w\s-]", "", title.strip())[:100]
                if clean_title:
                    return clean_title

        return f"ChatGPT Conversation {index + 1}"

    async def _store_conversation_db(
        self, title: str, messages: List[Dict], session_id: str, index: int, db_pool
    ) -> int:
        """Store conversation in database"""

        async with db_pool.acquire() as conn:

            # Create conversation
            conv_id = str(uuid.uuid4())
            unique_session_id = f"{session_id}_{index}"

            await conn.execute(
                """
                INSERT INTO conversations (id, session_id, title, created_at, updated_at, meta)
                VALUES ($1, $2, $3, $4, $5, $6)
            """,
                conv_id,
                unique_session_id,
                title,
                datetime.now(),
                datetime.now(),
                {
                    "source": "chatgpt_json_export",
                    "source_index": index,
                    "total_messages": len(messages),
                    "import_timestamp": datetime.now().isoformat(),
                },
            )

            # Store messages
            stored_count = 0

            for msg in messages:
                try:
                    msg_id = str(uuid.uuid4())

                    await conn.execute(
                        """
                        INSERT INTO messages (id, conversation_id, role, content, message_type, created_at, meta)
                        VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                        msg_id,
                        conv_id,
                        msg["role"],
                        msg["content"],
                        "chatgpt_json_import",
                        datetime.now(),
                        {"order": msg["order"], "source": "chatgpt_json"},
                    )

                    stored_count += 1

                except Exception as e:
                    print(f"⚠️ Error storing message: {e}")
                    continue

            return stored_count


# 2. Debug Version des JSON Parsers:


class FixedChatGPTJSONParser:
    """Fixed version with database and content extraction fixes"""

    def __init__(self, db_url: str = "postgresql://agent:secret@postgres:5432/agentic"):
        self.db_url = db_url

    async def parse_json_file(self, json_file: UploadFile, session_id: str) -> Dict:
        """Parse with fixes applied"""

        print(f"\n🚀 FIXED: Starting ChatGPT JSON import")
        print(f"📋 Session ID: {session_id}")

        try:
            # Read and parse JSON
            json_content = await json_file.read()
            json_text = json_content.decode("utf-8", errors="ignore")

            file_size_mb = len(json_content) / 1024 / 1024
            print(f"📊 File size: {file_size_mb:.1f}MB")

            data = json.loads(json_text)
            print(f"✅ JSON parsed: {type(data)}")

            # Extract conversations
            conversations = self._extract_conversations(data)
            print(f"💬 Found {len(conversations)} conversations")

            if len(conversations) == 0:
                return {
                    "success": False,
                    "error": "No conversations found",
                    "total_conversations": 0,
                    "total_messages": 0,
                }

            # Setup database
            db_pool = await asyncpg.create_pool(self.db_url)

            try:
                total_messages = 0
                processed_conversations = 0
                errors = []

                # Process first 5 conversations for testing
                for i, conv_data in enumerate(conversations[:5]):
                    print(f"\n--- Processing conversation {i + 1} ---")
                    try:
                        result = await self._process_conversation_fixed(
                            conv_data, session_id, i, db_pool
                        )

                        if result["success"]:
                            total_messages += result["message_count"]
                            processed_conversations += 1
                            print(f"✅ Success: {result['message_count']} messages")
                        else:
                            errors.append(f"Conv {i + 1}: {result['error']}")
                            print(f"❌ Failed: {result['error']}")

                    except Exception as e:
                        errors.append(f"Conv {i + 1} exception: {str(e)}")
                        print(f"❌ Exception: {e}")

                print(
                    f"\n🎯 Results: {processed_conversations} conversations, {total_messages} messages"
                )

                return {
                    "success": True,
                    "session_id": session_id,
                    "total_conversations": processed_conversations,
                    "total_messages": total_messages,
                    "errors": errors,
                    "file_size_mb": file_size_mb,
                }

            finally:
                await db_pool.close()

        except Exception as e:
            print(f"❌ Parser exception: {e}")
            import traceback

            traceback.print_exc()
            return {
                "success": False,
                "error": str(e),
                "total_conversations": 0,
                "total_messages": 0,
            }

    def _extract_conversations(self, data: Any) -> List[Dict]:
        """Simple conversation extraction"""
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and "conversations" in data:
            return data["conversations"]
        else:
            return []

    async def _process_conversation_fixed(
        self, conv_data: Dict, session_id: str, index: int, db_pool
    ) -> Dict:
        """Fixed conversation processing"""

        try:
            # Extract messages from mapping
            messages = []
            mapping = conv_data.get("mapping", {})

            for node_id, node in mapping.items():
                if (
                    not isinstance(node, dict)
                    or "message" not in node
                    or not node["message"]
                ):
                    continue

                msg = node["message"]
                author = msg.get("author", {})
                role = (
                    author.get("role", "").lower() if isinstance(author, dict) else ""
                )

                if role not in ["user", "assistant"]:
                    continue

                # FIXED content extraction
                content = self._extract_content_fixed(msg)
                if content and len(content) > 10:
                    messages.append(
                        {
                            "role": role,
                            "content": content,
                            "timestamp": msg.get("create_time", 0),
                            "order": len(messages),
                        }
                    )

            # Sort by timestamp
            messages.sort(key=lambda x: x.get("timestamp", 0))

            if not messages:
                return {
                    "success": False,
                    "error": "No messages found",
                    "message_count": 0,
                }

            # Get title
            title = conv_data.get("title", f"Conversation {index + 1}")
            title = (
                re.sub(r"[^\w\s-]", "", title.strip())[:100]
                or f"Conversation {index + 1}"
            )

            # FIXED database storage
            stored_count = await self._store_conversation_fixed(
                title, messages, session_id, index, db_pool
            )

            return {"success": True, "message_count": stored_count, "title": title}

        except Exception as e:
            return {"success": False, "error": str(e), "message_count": 0}

    def _extract_content_fixed(self, msg: Dict) -> str:
        """FIXED content extraction that handles dict content"""

        # Handle dict content with parts
        content = msg.get("content")
        if isinstance(content, dict):
            parts = content.get("parts", [])
            if isinstance(parts, list):
                text_parts = []
                for part in parts:
                    if isinstance(part, str) and part.strip():
                        text_parts.append(part.strip())
                    elif isinstance(part, dict) and "text" in part:
                        part_text = part["text"]
                        if isinstance(part_text, str) and part_text.strip():
                            text_parts.append(part_text.strip())

                if text_parts:
                    return "\n".join(text_parts)

        # Fallback to string content
        elif isinstance(content, str) and content.strip():
            return content.strip()

        # Try other fields
        for field in ["text", "message"]:
            value = msg.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()

        return ""

    async def _store_conversation_fixed(
        self, title: str, messages: List[Dict], session_id: str, index: int, db_pool
    ) -> int:
        """FIXED database storage with proper JSON serialization"""

        try:
            async with db_pool.acquire() as conn:
                conv_id = str(uuid.uuid4())
                unique_session_id = f"{session_id}_{index}"

                # FIXED: Serialize meta as JSON string
                meta_data = {
                    "source": "chatgpt_json_fixed",
                    "source_index": index,
                    "total_messages": len(messages),
                    "import_timestamp": datetime.now().isoformat(),
                }

                await conn.execute(
                    """
                    INSERT INTO conversations (id, session_id, title, created_at, updated_at, meta)
                    VALUES ($1, $2, $3, $4, $5, $6)
                """,
                    conv_id,
                    unique_session_id,
                    title,
                    datetime.now(),
                    datetime.now(),
                    json.dumps(meta_data),  # FIXED: JSON string instead of dict
                )

                # Store messages
                stored_count = 0
                for msg in messages:
                    try:
                        msg_id = str(uuid.uuid4())

                        # FIXED: Message meta as JSON string too
                        message_meta = {
                            "order": msg["order"],
                            "source": "chatgpt_json_fixed",
                        }

                        await conn.execute(
                            """
                            INSERT INTO messages (id, conversation_id, role, content, message_type, created_at, meta)
                            VALUES ($1, $2, $3, $4, $5, $6, $7)
                        """,
                            msg_id,
                            conv_id,
                            msg["role"],
                            msg["content"],
                            "chatgpt_json_import",
                            datetime.now(),
                            json.dumps(message_meta),  # FIXED: JSON string
                        )

                        stored_count += 1

                    except Exception as e:
                        print(f"❌ Message storage error: {e}")
                        continue

                print(f"✅ Stored conversation: {title} ({stored_count} messages)")
                return stored_count

        except Exception as e:
            print(f"❌ Conversation storage error: {e}")
            return 0
