#!/usr/bin/env python3
"""
API testing script to verify all endpoints work correctly
"""

import asyncio
import json
import time
from datetime import datetime

import httpx


class AgenticAPITester:
    def __init__(self, base_url="http://localhost:8000"):
        self.base_url = base_url
        self.session_id = f"test_session_{int(time.time())}"

    async def test_health(self):
        """Test health endpoint"""
        print("\n🏥 Testing health endpoint...")

        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self.base_url}/health")

            if response.status_code == 200:
                data = response.json()
                print(f"✅ Health check passed: {data['status']}")
                return True
            else:
                print(f"❌ Health check failed: {response.status_code}")
                return False

    async def test_message_creation(self):
        """Test message creation and classification"""
        print("\n💬 Testing message creation...")

        test_messages = [
            "I want to build a machine learning application for image recognition",
            "What are the best practices for REST API design?",
            "I had a dream about flying over mountains",
            "How do I optimize PostgreSQL database performance?",
            "I'm thinking about starting a tech startup",
        ]

        message_ids = []

        async with httpx.AsyncClient() as client:
            for i, content in enumerate(test_messages):
                print(f"  📝 Sending message {i+1}: {content[:50]}...")

                response = await client.post(
                    f"{self.base_url}/api/messages",
                    json={
                        "session_id": self.session_id,
                        "content": content,
                        "role": "user",
                        "message_type": "text",
                    },
                )

                if response.status_code == 200:
                    data = response.json()
                    message_ids.append(data["message_id"])
                    print(f"    ✅ Message created: {data['message_id']}")
                else:
                    print(f"    ❌ Failed to create message: {response.status_code}")
                    print(f"    Response: {response.text}")

        return message_ids

    async def test_conversation_retrieval(self):
        """Test conversation retrieval"""
        print("\n📋 Testing conversation retrieval...")

        # Wait a bit for classifications to process
        print("  ⏳ Waiting for classifications to process...")
        await asyncio.sleep(5)

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/api/conversations/{self.session_id}"
            )

            if response.status_code == 200:
                data = response.json()
                print(
                    f"✅ Retrieved conversation with {data['message_count']} messages"
                )

                # Check for classifications
                classified_count = sum(
                    1 for msg in data["messages"] if msg.get("classification")
                )
                print(
                    f"  📊 {classified_count}/{data['message_count']} messages classified"
                )

                # Show sample classification
                for msg in data["messages"]:
                    if msg.get("classification"):
                        cl = msg["classification"]
                        print(
                            f"  🏷️  Sample: '{msg['content'][:50]}...' → {cl.get('intent')} "
                            f"({cl.get('confidence', 0)}% confidence)"
                        )
                        if cl.get("tags"):
                            print(f"      Tags: {', '.join(cl['tags'][:3])}")
                        break

                return True
            else:
                print(f"❌ Failed to retrieve conversation: {response.status_code}")
                return False

    async def test_analytics_status(self):
        """Test analytics status"""
        print("\n📊 Testing analytics status...")

        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self.base_url}/api/analytics/status")

            if response.status_code == 200:
                data = response.json()
                print(f"✅ Analytics status: {data['status']}")

                if "details" in data:
                    details = data["details"]
                    print(f"  📈 Messages: {details.get('messages', 0)}")
                    print(f"  💬 Conversations: {details.get('conversations', 0)}")
                    print(
                        f"  🏷️  Tags: {details.get('tags', 0)} ({details.get('unique_tags', 0)} unique)"
                    )

                return True
            else:
                print(f"❌ Analytics status failed: {response.status_code}")
                return False

    async def test_clustering(self):
        """Test clustering functionality"""
        print("\n🔄 Testing clustering...")

        async with httpx.AsyncClient(timeout=60.0) as client:
            # Trigger clustering
            response = await client.post(
                f"{self.base_url}/api/analytics/cluster-update?force=true"
            )

            if response.status_code == 200:
                print("✅ Clustering triggered")

                # Wait for clustering to complete
                print("  ⏳ Waiting for clustering to complete...")
                await asyncio.sleep(10)

                # Check cluster status
                status_response = await client.get(
                    f"{self.base_url}/api/analytics/cluster-status"
                )

                if status_response.status_code == 200:
                    status_data = status_response.json()
                    if status_data.get("updated"):
                        print(
                            f"✅ Clustering completed: {status_data.get('cluster_count', 0)} clusters"
                        )

                        # Get cluster details
                        clusters_response = await client.get(
                            f"{self.base_url}/api/analytics/clusters"
                        )

                        if clusters_response.status_code == 200:
                            clusters_data = clusters_response.json()
                            print(
                                f"  📊 Total clusters: {clusters_data.get('cluster_count', 0)}"
                            )

                            for cluster in clusters_data.get("clusters", [])[:3]:
                                print(
                                    f"    🗂️  Cluster {cluster['cluster_id']}: "
                                    f"{cluster['tag_count']} tags "
                                    f"({', '.join(cluster['tags'][:3])})"
                                )

                        return True
                    else:
                        print(
                            f"⚠️  Clustering not needed: {status_data.get('reason', 'Unknown')}"
                        )
                        return True
                else:
                    print(
                        f"❌ Cluster status check failed: {status_response.status_code}"
                    )
                    return False
            else:
                print(f"❌ Clustering trigger failed: {response.status_code}")
                return False

    async def test_search(self):
        """Test search functionality with correct modes"""
        print("\n🔍 Testing search...")

        search_queries = [
            ("machine learning", "quick"),
            ("database", "dynamic"),
            ("startup", "quick"),
            ("dreams", "dynamic"),
        ]

        async with httpx.AsyncClient() as client:
            for query, search_mode in search_queries:
                print(f"  🔎 Searching for: '{query}' (mode: {search_mode})")

                response = await client.get(
                    f"{self.base_url}/api/analytics/search",
                    params={
                        "query": query,
                        "limit": 3,
                        "search_type": search_mode,  # Use specific modes
                    },
                )

                if response.status_code == 200:
                    data = response.json()
                    print(
                        f"    ✅ Found {data['result_count']} results ({data['search_type']})"
                    )

                    for result in data["results"][:2]:
                        print(
                            f"      📄 Score: {result['score']:.3f} - "
                            f"{result['content'][:60]}..."
                        )
                else:
                    print(f"    ❌ Search failed: {response.status_code}")
                    print(f"    Response: {response.text[:200]}")
                    return False

        return True

    async def run_full_test(self):
        """Run all tests"""
        print("🚀 Starting Agentic API Test Suite")
        print("=" * 50)

        tests = [
            ("Health Check", self.test_health),
            ("Message Creation", self.test_message_creation),
            ("Conversation Retrieval", self.test_conversation_retrieval),
            ("Analytics Status", self.test_analytics_status),
            ("Clustering", self.test_clustering),
            ("Search", self.test_search),
        ]

        results = {}

        for test_name, test_func in tests:
            try:
                start_time = time.time()
                result = await test_func()
                duration = time.time() - start_time

                results[test_name] = {"passed": result, "duration": duration}

            except Exception as e:
                print(f"❌ {test_name} failed with exception: {e}")
                results[test_name] = {"passed": False, "error": str(e)}

        # Print summary
        print("\n" + "=" * 50)
        print("📊 TEST SUMMARY")
        print("=" * 50)

        passed = sum(1 for r in results.values() if r["passed"])
        total = len(results)

        for test_name, result in results.items():
            status = "✅ PASS" if result["passed"] else "❌ FAIL"
            duration = (
                f"({result.get('duration', 0):.1f}s)" if "duration" in result else ""
            )
            print(f"{status} {test_name} {duration}")

            if not result["passed"] and "error" in result:
                print(f"      Error: {result['error']}")

        print(f"\n🎯 Overall: {passed}/{total} tests passed")

        if passed == total:
            print(
                "🎉 All tests passed! Your Agentic Knowledge System is working perfectly!"
            )
        else:
            print("⚠️  Some tests failed. Check the logs above for details.")

        return passed == total


async def main():
    tester = AgenticAPITester()
    success = await tester.run_full_test()

    if not success:
        exit(1)


if __name__ == "__main__":
    asyncio.run(main())
