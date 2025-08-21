# ============================================================================
# USAGE EXAMPLES
# ============================================================================

"""
# 1. Single file upload
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes.md" \
  -F "auto_tag=true" \
  -F "cluster=true"

# 2. Multiple files
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes1.md" \
  -F "files=@notes2.md" \
  -F "files=@chatgpt-export.json" \
  -F "auto_tag=true" \
  -F "cluster=true"

# 3. Entire folder as ZIP
curl -X POST http://localhost:8000/api/bulk-import/folder \
  -F "folder_zip=@knowledge-dump.zip" \
  -F "auto_tag=true" \
  -F "cluster=true" \
  -F "file_filter=*.md"

# 4. Check job status  
curl http://localhost:8000/api/bulk-import/status/{job_id}

# 5. List all jobs
curl http://localhost:8000/api/bulk-import/jobs
"""

# ============================================================================
# EXAMPLE FILE FORMATS SUPPORTED
# ============================================================================

# 1. MARKDOWN FILES (.md, .txt)
markdown_example = """
# My Project Ideas

## AI-powered Note System
This could revolutionize how we organize knowledge...

## Startup Concept: Smart Garden
IoT sensors + machine learning for automated plant care...

# Personal Reflections

Yesterday I had an interesting dream about flying...
"""

# 2. CHATGPT CONVERSATION EXPORT (.json)
chatgpt_export_example = {
    "conversations": [
        {
            "id": "conv-123",
            "messages": [
                {"role": "user", "content": "Help me plan a machine learning project"},
                {
                    "role": "assistant",
                    "content": "I'd be happy to help you plan your ML project...",
                },
                {
                    "role": "user",
                    "content": "What about using neural networks for image recognition?",
                },
            ],
        }
    ]
}

# Alternative ChatGPT format
chatgpt_simple_format = [
    {
        "role": "user",
        "content": "I want to build a startup that combines AI with sustainable agriculture",
    },
    {
        "role": "assistant",
        "content": "That's an exciting combination! Here are some ideas...",
    },
]

# ============================================================================
# PYTHON CLIENT EXAMPLE
# ============================================================================

import asyncio
from pathlib import Path

import httpx


class BulkImportClient:
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url

    async def upload_folder(self, folder_path: str, file_pattern: str = "*.md"):
        """Upload entire folder of knowledge files"""

        # Create ZIP from folder
        import tempfile
        import zipfile

        folder = Path(folder_path)

        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as temp_zip:
            with zipfile.ZipFile(temp_zip.name, "w") as zip_file:
                for file_path in folder.rglob(file_pattern):
                    if file_path.is_file():
                        zip_file.write(file_path, file_path.relative_to(folder))

            # Upload ZIP
            async with httpx.AsyncClient() as client:
                with open(temp_zip.name, "rb") as zip_content:
                    response = await client.post(
                        f"{self.base_url}/api/bulk-import/folder",
                        files={"folder_zip": zip_content},
                        data={
                            "auto_tag": "true",
                            "cluster": "true",
                            "file_filter": file_pattern,
                        },
                    )

                return response.json()

    async def monitor_job(self, job_id: str):
        """Monitor job progress until completion"""

        async with httpx.AsyncClient() as client:
            while True:
                response = await client.get(
                    f"{self.base_url}/api/bulk-import/status/{job_id}"
                )

                status = response.json()
                print(
                    f"Job {job_id}: {status['status']} - "
                    f"{status['progress']['processed']}/{status['progress']['total']} files"
                )

                if status["status"] in ["completed", "failed", "partial"]:
                    return status

                await asyncio.sleep(2)  # Check every 2 seconds


# Usage:
# client = BulkImportClient()
# job = await client.upload_folder("./my-knowledge-base", "*.md")
# result = await client.monitor_job(job['job_id'])

# ============================================================================
# BATCH PROCESSING SCRIPT
# ============================================================================

#!/usr/bin/env python3
"""
Batch processing script for local knowledge dumps
Save as: scripts/batch_import.py
"""

import argparse
import asyncio
import sys
from pathlib import Path


async def batch_import_knowledge(
    folder_path: str, api_url: str = "http://localhost:8000"
):
    """Import entire knowledge folder via API"""

    folder = Path(folder_path)
    if not folder.exists():
        print(f"❌ Folder not found: {folder_path}")
        return False

    # Find supported files
    supported_files = []
    for pattern in ["**/*.md", "**/*.txt", "**/*.json"]:
        supported_files.extend(folder.glob(pattern))

    if not supported_files:
        print(f"❌ No supported files found in {folder_path}")
        return False

    print(f"📁 Found {len(supported_files)} files to import")

    # Create temporary ZIP
    import tempfile
    import zipfile

    with tempfile.NamedTemporaryFile(suffix=".zip") as temp_zip:
        with zipfile.ZipFile(temp_zip.name, "w") as zip_file:
            for file_path in supported_files:
                rel_path = file_path.relative_to(folder)
                zip_file.write(file_path, rel_path)
                print(f"  📄 Added: {rel_path}")

        # Upload via API
        print(f"\n🚀 Uploading to {api_url}...")

        import httpx

        async with httpx.AsyncClient(timeout=300.0) as client:
            with open(temp_zip.name, "rb") as zip_content:
                response = await client.post(
                    f"{api_url}/api/bulk-import/folder",
                    files={
                        "folder_zip": ("knowledge.zip", zip_content, "application/zip")
                    },
                    data={"auto_tag": "true", "cluster": "true", "file_filter": "*"},
                )

                if response.status_code == 200:
                    result = response.json()
                    job_id = result["job_id"]
                    print(f"✅ Upload started! Job ID: {job_id}")

                    # Monitor progress
                    while True:
                        status_response = await client.get(
                            f"{api_url}/api/bulk-import/status/{job_id}"
                        )

                        if status_response.status_code == 200:
                            status = status_response.json()
                            progress = status["progress"]

                            print(
                                f"📊 Progress: {progress['processed']}/{progress['total']} files "
                                f"(errors: {progress['errors']})"
                            )

                            if status["status"] in ["completed", "failed", "partial"]:
                                print(f"\n🎯 Final status: {status['status']}")

                                if status["status"] == "completed":
                                    results = status["results"]
                                    print(
                                        f"✅ Success! Processed {results['files_processed']} files"
                                    )
                                    print(
                                        f"📊 Total messages extracted: {results['total_messages']}"
                                    )
                                    print(
                                        f"💬 Conversation ID: {results['conversation_id']}"
                                    )
                                    if results.get("clustering_triggered"):
                                        print("🧠 Dynamic clustering updated")
                                    return True

                                elif status["status"] == "partial":
                                    results = status["results"]
                                    print(
                                        f"⚠️  Partial success: {results['files_processed']} processed, "
                                        f"{results['files_failed']} failed"
                                    )
                                    print("❌ Errors:")
                                    for error in status["error_log"][
                                        -5:
                                    ]:  # Show last 5 errors
                                        print(f"  - {error}")
                                    return True

                                else:  # failed
                                    print("❌ Import failed:")
                                    for error in status["error_log"]:
                                        print(f"  - {error}")
                                    return False

                        await asyncio.sleep(3)  # Check every 3 seconds

                else:
                    print(f"❌ Upload failed: {response.status_code}")
                    print(response.text)
                    return False


# CLI usage for the batch script
async def main():
    parser = argparse.ArgumentParser(
        description="Batch import knowledge to Agentic system"
    )
    parser.add_argument("folder", help="Path to knowledge folder")
    parser.add_argument(
        "--api-url",
        default="http://localhost:8000",
        help="API base URL (default: http://localhost:8000)",
    )

    args = parser.parse_args()

    success = await batch_import_knowledge(args.folder, args.api_url)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    asyncio.run(main())

# ============================================================================
# TESTING & VALIDATION
# ============================================================================

# Test script to verify bulk import works
test_bulk_import = """
#!/usr/bin/env python3

import asyncio
import httpx
import tempfile
import json
from pathlib import Path

async def test_bulk_import():
    '''Test bulk import functionality'''
    
    print("🧪 Testing Bulk Import System")
    print("=" * 50)
    
    # Create test files
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        
        # Test markdown file
        md_file = temp_path / "test_notes.md"
        md_file.write_text('''
# My AI Project Ideas

## Smart Task Manager
A task manager that learns from your patterns and suggests optimizations.

## Dream Journal App  
An app that analyzes dream patterns and finds connections to daily life.

# Personal Thoughts

Today I realized that combining meditation with programming might lead to better focus.
        '''.strip())
        
        # Test ChatGPT export
        json_file = temp_path / "chatgpt_export.json"
        json_file.write_text(json.dumps({
            "conversations": [
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": "I want to build a startup that combines AI with sustainable living"
                        },
                        {
                            "role": "assistant", 
                            "content": "That's a fascinating combination! Here are some ideas..."
                        },
                        {
                            "role": "user",
                            "content": "What about using machine learning to optimize home energy usage?"
                        }
                    ]
                }
            ]
        }, indent=2))
        
        # Test text file
        txt_file = temp_path / "random_thoughts.txt"
        txt_file.write_text('''
I had an interesting conversation about the future of work today.

Remote work is changing how we think about productivity and creativity.

Maybe there's a connection between physical space and mental clarity that we haven't fully explored yet.
        '''.strip())
        
        print(f"📁 Created test files in {temp_dir}")
        
        # Upload files via API
        api_url = "http://localhost:8000"
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            # Test individual file upload
            print("\\n🚀 Testing individual file upload...")
            
            with open(md_file, 'rb') as f:
                response = await client.post(
                    f"{api_url}/api/bulk-import/upload",
                    files={"files": ("test_notes.md", f, "text/markdown")},
                    data={"auto_tag": "true", "cluster": "true"}
                )
            
            if response.status_code == 200:
                result = response.json()
                print(f"✅ Single file upload successful: {result['job_id']}")
                
                # Monitor job
                await monitor_job(client, api_url, result['job_id'])
            else:
                print(f"❌ Single file upload failed: {response.status_code}")
                print(response.text)
            
            # Test multiple file upload
            print("\\n🚀 Testing multiple file upload...")
            
            files = []
            for file_path in [md_file, json_file, txt_file]:
                files.append(("files", (file_path.name, open(file_path, 'rb'), "text/plain")))
            
            try:
                response = await client.post(
                    f"{api_url}/api/bulk-import/upload",
                    files=files,
                    data={"auto_tag": "true", "cluster": "true"}
                )
                
                if response.status_code == 200:
                    result = response.json()
                    print(f"✅ Multi-file upload successful: {result['job_id']}")
                    
                    # Monitor job
                    await monitor_job(client, api_url, result['job_id'])
                else:
                    print(f"❌ Multi-file upload failed: {response.status_code}")
                    print(response.text)
            finally:
                # Close file handles
                for _, (_, file_handle, _) in files:
                    file_handle.close()

async def monitor_job(client, api_url, job_id):
    '''Monitor job until completion'''
    
    print(f"👀 Monitoring job {job_id}...")
    
    for attempt in range(30):  # Max 30 attempts (60 seconds)
        try:
            response = await client.get(f"{api_url}/api/bulk-import/status/{job_id}")
            
            if response.status_code == 200:
                status = response.json()
                progress = status['progress']
                
                print(f"  📊 {status['status']}: {progress['processed']}/{progress['total']} "
                      f"(errors: {progress['errors']})")
                
                if status['status'] in ['completed', 'failed', 'partial']:
                    if status['status'] == 'completed':
                        results = status['results']
                        print(f"  ✅ Job completed! Messages: {results.get('total_messages', 0)}")
                    else:
                        print(f"  ⚠️  Job finished with status: {status['status']}")
                        if status['error_log']:
                            print(f"  ❌ Errors: {status['error_log'][-1]}")
                    break
            else:
                print(f"  ❌ Status check failed: {response.status_code}")
                break
                
        except Exception as e:
            print(f"  ⚠️ Status check error: {e}")
        
        await asyncio.sleep(2)
    else:
        print("  ⏰ Timeout waiting for job completion")

# Run test
# asyncio.run(test_bulk_import())
"""

# ============================================================================
# CURL EXAMPLES FOR QUICK TESTING
# ============================================================================

curl_examples = """
# 1. Quick test with a single markdown file
echo "# Test Note\\n\\nThis is a test note for bulk import." > test.md
curl -X POST http://localhost:8000/api/bulk-import/upload \\
  -F "files=@test.md" \\
  -F "auto_tag=true" \\
  -F "cluster=true"

# Response: {"job_id": "12345-abcde", "status": "processing", ...}

# 2. Check job status
curl http://localhost:8000/api/bulk-import/status/12345-abcde

# 3. Upload multiple files at once
curl -X POST http://localhost:8000/api/bulk-import/upload \\
  -F "files=@notes1.md" \\
  -F "files=@notes2.md" \\
  -F "files=@chatgpt-export.json" \\
  -F "auto_tag=true" \\
  -F "cluster=true"

# 4. Upload entire folder as ZIP
zip -r knowledge.zip ./my-notes-folder/
curl -X POST http://localhost:8000/api/bulk-import/folder \\
  -F "folder_zip=@knowledge.zip" \\
  -F "auto_tag=true" \\
  -F "cluster=true" \\
  -F "file_filter=*.md"

# 5. List all import jobs
curl http://localhost:8000/api/bulk-import/jobs

# 6. Test with ChatGPT export
cat > chatgpt-test.json << 'EOF'
{
  "conversations": [
    {
      "messages": [
        {
          "role": "user",
          "content": "Help me plan a machine learning project for smart agriculture"
        },
        {
          "role": "user", 
          "content": "What sensors would I need for soil monitoring?"
        }
      ]
    }
  ]
}
EOF

curl -X POST http://localhost:8000/api/bulk-import/upload \\
  -F "files=@chatgpt-test.json" \\
  -F "auto_tag=true" \\
  -F "cluster=true"
"""

# ============================================================================
# PRODUCTION CONSIDERATIONS
# ============================================================================

production_notes = """
🚀 PRODUCTION DEPLOYMENT NOTES

1. **File Size Limits**
   - Current: 100MB per file
   - Adjust in FileProcessor.max_file_size
   - Consider nginx/proxy limits

2. **Concurrency & Performance**
   - Background processing with FastAPI BackgroundTasks
   - Consider Celery for heavy workloads
   - Rate limiting for bulk uploads

3. **Storage & Cleanup**
   - Temporary files cleaned automatically
   - Job data kept in memory (consider Redis/database)
   - Implement job cleanup after completion

4. **Error Handling**
   - Individual file failures don't stop batch
   - Detailed error logging
   - Partial success support

5. **Monitoring**
   - Job progress tracking
   - Processing time estimates
   - Resource usage monitoring

6. **Security**
   - File type validation
   - Content scanning for malicious files
   - User authentication/authorization
   - Upload rate limiting

7. **Scalability**
   - Horizontal scaling with job queues
   - Database optimization for large datasets
   - Vector storage scaling (Qdrant)

8. **API Integration**
   - Webhooks for job completion
   - Batch status endpoints
   - Export functionality
"""

print("📚 Bulk Import System Ready!")
print("=" * 50)
print("Features:")
print("✅ Markdown & text file processing")
print("✅ ChatGPT conversation import")
print("✅ ZIP folder upload")
print("✅ Async background processing")
print("✅ Auto-tagging & clustering")
print("✅ Progress monitoring")
print("✅ Error handling & partial success")
print("✅ Multiple file format support")
print("")
print("🚀 Ready for production-scale knowledge import!")
