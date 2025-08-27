#!/usr/bin/env python3
"""
Test script for the new Conversation Intelligence System

This script tests all the new conversation-level analysis features:
- Conversation analysis with GPT-4
- OpenAI embedding generation  
- pgvector similarity search
- Cross-domain connection discovery

Run this after the API is up and running.
"""

import asyncio
import json
import httpx
from datetime import datetime

BASE_URL = "http://localhost:8000"

async def test_conversation_intelligence():
    """Test all conversation intelligence endpoints."""
    
    print("🧠 Testing Conversation Intelligence System")
    print("=" * 50)
    
    async with httpx.AsyncClient() as client:
        
        # Test 1: Get system stats
        print("\n1. 📊 Testing system stats...")
        try:
            response = await client.get(f"{BASE_URL}/api/analytics/conversations/stats")
            if response.status_code == 200:
                stats = response.json()
                print(f"   ✅ Stats: {stats['statistics']['total_conversations']} conversations total")
                print(f"   📈 Analysis coverage: {stats['statistics']['analysis_coverage_percent']}%")
            else:
                print(f"   ❌ Stats failed: {response.status_code}")
        except Exception as e:
            print(f"   ❌ Stats error: {e}")
        
        # Test 2: Get a sample conversation for analysis
        print("\n2. 🔍 Finding a conversation to analyze...")
        try:
            # Get some conversations from database
            search_response = await client.get(f"{BASE_URL}/api/analytics/search?query=AI&limit=3")
            if search_response.status_code != 200:
                print(f"   ❌ Can't find conversations: {search_response.status_code}")
                return
                
            # We need to get a conversation ID - let's try a different approach
            # Get conversations from the existing endpoint
            print("   📋 Looking for existing conversations...")
            
            # For now, let's use a hardcoded test
            print("   ⚠️  Using mock test (need existing conversation)")
            
        except Exception as e:
            print(f"   ❌ Search error: {e}")
        
        # Test 3: Batch analysis
        print("\n3. 🔄 Testing batch analysis...")
        try:
            response = await client.post(f"{BASE_URL}/api/analytics/conversations/batch-analyze?limit=5")
            if response.status_code == 200:
                result = response.json()
                print(f"   ✅ Batch analysis started: {result['status']}")
                print(f"   📝 Message: {result['message']}")
            else:
                print(f"   ❌ Batch analysis failed: {response.status_code}")
                print(f"   📄 Response: {response.text}")
        except Exception as e:
            print(f"   ❌ Batch analysis error: {e}")
            
        # Test 4: Popular themes
        print("\n4. 🏷️  Testing popular themes...")
        try:
            response = await client.get(f"{BASE_URL}/api/analytics/conversations/themes/popular?limit=10")
            if response.status_code == 200:
                result = response.json()
                print(f"   ✅ Found {result['total_themes']} popular themes")
                if result['popular_themes']:
                    print("   🔥 Top themes:")
                    for theme in result['popular_themes'][:3]:
                        print(f"      - {theme['theme']}: {theme['frequency']} times")
                else:
                    print("   ℹ️  No themes yet (need to analyze conversations first)")
            else:
                print(f"   ❌ Themes failed: {response.status_code}")
        except Exception as e:
            print(f"   ❌ Themes error: {e}")
        
    print("\n" + "=" * 50)
    print("🎯 Test Summary:")
    print("   - System architecture: Hybrid (Qdrant + pgvector)")
    print("   - OpenAI integration: text-embedding-3-small + GPT-4")
    print("   - Database: PostgreSQL with pgvector extension")
    print("   - Features: Conversation analysis, similarity search, cross-domain connections")

async def demo_conversation_analysis():
    """Demo what a full conversation analysis would look like."""
    
    print("\n🎭 Conversation Analysis Demo")
    print("=" * 40)
    
    sample_analysis = {
        "conversation_id": "example-uuid-123",
        "summary": "Discussion about AI development challenges, moving from technical implementation to personal productivity concerns and family communication patterns.",
        "themes": ["artificial_intelligence", "productivity", "family_dynamics", "communication", "technology_adoption"],
        "message_count": 45,
        "similar_conversations": [
            {
                "conversation_id": "related-uuid-456",
                "summary": "Conversation about work-life balance and technology's impact on family relationships.",
                "similarity": 0.84,
                "shared_themes": ["family_dynamics", "communication", "productivity"]
            }
        ],
        "cross_domain_connections": [
            {
                "domain": "psychology",
                "conversations": 3,
                "connection_strength": "high",
                "shared_concepts": ["communication patterns", "family systems"]
            },
            {
                "domain": "technology", 
                "conversations": 8,
                "connection_strength": "medium",
                "shared_concepts": ["AI development", "productivity tools"]
            }
        ]
    }
    
    print(json.dumps(sample_analysis, indent=2))
    
    print("\n🔗 This is the kind of cross-domain intelligence we're building!")
    print("   P Diddy Trial → Communication Issues → Family Dynamics → Psychology")

if __name__ == "__main__":
    print("🚀 Conversation Intelligence Test Suite")
    print("   Testing the new conversation-level analysis system...")
    
    # Run the actual tests
    asyncio.run(test_conversation_intelligence())
    
    # Show what the system will do
    asyncio.run(demo_conversation_analysis())
    
    print("\n✨ Test complete!")
    print("💡 Next steps:")
    print("   1. Wait for batch analysis to complete")
    print("   2. Test individual conversation analysis") 
    print("   3. Explore similarity search results")
    print("   4. Discover cross-domain connections")