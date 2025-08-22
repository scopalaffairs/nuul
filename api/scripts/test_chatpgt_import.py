async def test_json_import():
    """Test mit echtem conversations.json"""

    print("🧪 Testing Smart ChatGPT JSON Import")
    print("=" * 60)

    json_file_path = "./conversations.json"  # <-- ANPASSEN

    if not Path(json_file_path).exists():
        print(f"❌ File not found: {json_file_path}")
        return

    async with httpx.AsyncClient(timeout=600.0) as client:
        print(f"📁 Testing with: {json_file_path}")

        with open(json_file_path, "rb") as f:
            response = await client.post(
                "http://localhost:8000/api/bulk-import/chatgpt-json",
                files={"file": ("conversations.json", f, "application/json")},
                data={"auto_tag": "false", "cluster": "true"},
            )

        if response.status_code == 200:
            result = response.json()
            job_id = result["job_id"]

            print(f"✅ Upload successful! Job ID: {job_id}")

            result = response.json()
            job_id = result["job_id"]
            session_id = result["session_id"]

            print(f"✅ Upload successful!")
            print(f"📋 Job ID: {job_id}")
            print(f"🔗 Session ID: {session_id}")
            print()
            print("👀 Monitoring progress (this may take several minutes)...")

            # Poll for status
            last_status = None
            for attempt in range(300):  # 5 minutes max
                try:
                    status_response = await client.get(
                        f"http://localhost:8000/api/bulk-import/status/{job_id}"
                    )

                    if status_response.status_code == 200:
                        status = status_response.json()

                        if status["status"] != last_status:
                            print(f"📊 Status: {status['status']}")
                            last_status = status["status"]

                        if status["status"] in ["completed", "failed", "partial"]:
                            print(f"\n🎯 Final Status: {status['status']}")

                            if status.get("results"):
                                results = status["results"]
                                print(f"📈 Results:")
                                print(
                                    f"   💬 Conversations: {results.get('conversations_processed', 0)}"
                                )
                                print(
                                    f"   📝 Messages: {results.get('messages_extracted', 0)}"
                                )
                                print(
                                    f"   📦 File Size: {results.get('file_size_mb', 0):.1f}MB"
                                )
                                print(
                                    f"   🧠 Clustering: {'✅' if results.get('clustering_triggered') else '❌'}"
                                )
                                print(f"   ❌ Errors: {results.get('errors', 0)}")

                                # Quick search test
                                print(f"\n🔍 Testing search in your imported data...")
                                search_response = await client.get(
                                    "http://localhost:8000/api/analytics/search",
                                    params={"query": "AI", "limit": 3},
                                )

                                if search_response.status_code == 200:
                                    search_data = search_response.json()
                                    print(
                                        f"   🎯 Found {search_data['result_count']} results for 'AI'"
                                    )

                                    for i, result in enumerate(
                                        search_data["results"][:2], 1
                                    ):
                                        print(
                                            f"   {i}. {result['content'][:80]}... (Score: {result['score']:.3f})"
                                        )

                                print(
                                    f"\n🌐 View conversations: http://localhost:8000/api/conversations/{session_id}_0"
                                )

                            break

                        elif status["status"] == "failed":
                            print("❌ Import failed:")
                            for error in status.get("error_log", []):
                                print(f"   - {error}")
                            break

                    await asyncio.sleep(2)  # Check every 2 seconds

                except Exception as e:
                    print(f"⚠️ Status check error: {e}")
                    break

            return True

        else:
            print(f"❌ Upload failed: {response.status_code}")
            print(response.text)
            return False


print("🎯 Smart ChatGPT JSON Parser Ready!")
print("=" * 50)
print("Features:")
print("✅ Umgeht Mapping-Chaos komplett")
print("✅ Multiple extraction strategies")
print("✅ Robuste message detection")
print("✅ Automatic deduplication")
print("✅ Flexible JSON structure handling")
print("✅ Background processing")
print("")
print("🧪 Test with:")
print("curl -X POST http://localhost:8000/api/bulk-import/chatgpt-json \\")
print('  -F "file=@conversations.json" \\')
print('  -F "cluster=true"')
