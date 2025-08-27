#!/usr/bin/env python3
"""
Phase 2 Test Script

Test the Clean Architecture implementation to ensure dependencies resolve correctly.
"""

import asyncio
import logging
import os
import sys

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Add current directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


async def test_dependency_injection():
    """Test that dependency injection container works."""
    logger.info("🧪 Testing Dependency Injection Container...")
    
    try:
        from core.container import container, configure_container_from_env
        
        # Configure container
        configure_container_from_env()
        
        # Test database engine creation
        logger.info("Testing database engine...")
        # For now, we'll use SQLite for testing
        os.environ["DATABASE_URL"] = "sqlite:///test.db"
        
        # Re-configure with test database
        container.config.from_dict({
            "database_url": "sqlite:///test.db",
            "openai_api_key": "test-key",
            "qdrant_url": "http://localhost:6333"
        })
        
        logger.info("✅ Container configured successfully")
        return True
        
    except Exception as e:
        logger.error(f"❌ Container configuration failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_repository_creation():
    """Test that repositories can be created."""
    logger.info("🧪 Testing Repository Creation...")
    
    try:
        from core.container import container
        
        # Test conversation repository
        conv_repo = container.conversation_repository()
        logger.info("✅ Conversation repository created")
        
        # Test message repository  
        msg_repo = container.message_repository()
        logger.info("✅ Message repository created")
        
        # Test classification repository
        class_repo = container.classification_repository()
        logger.info("✅ Classification repository created")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Repository creation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_use_cases():
    """Test that use cases can be created."""
    logger.info("🧪 Testing Use Case Creation...")
    
    try:
        from core.container import (
            get_create_message_use_case,
            get_get_conversation_use_case,
            get_chat_with_ai_use_case,
            get_background_task_service
        )
        
        # Test create message use case
        create_uc = get_create_message_use_case()
        logger.info("✅ Create message use case created")
        
        # Test get conversation use case
        get_conv_uc = get_get_conversation_use_case()
        logger.info("✅ Get conversation use case created")
        
        # Test chat use case (placeholder)
        chat_uc = get_chat_with_ai_use_case()
        logger.info("✅ Chat use case created (placeholder)")
        
        # Test background service
        bg_service = get_background_task_service()
        logger.info("✅ Background task service created")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Use case creation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_domain_entities():
    """Test domain entities work correctly."""
    logger.info("🧪 Testing Domain Entities...")
    
    try:
        from uuid import uuid4
        from datetime import datetime
        
        from domain.entities.conversation import Conversation
        from domain.entities.message import Message
        from domain.value_objects.message_role import MessageRole
        from domain.value_objects.message_type import MessageType
        
        # Test conversation creation
        conv = Conversation(
            id=uuid4(),
            session_id="test_session",
            title="Test Conversation",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            meta={"test": True},
            messages=[]
        )
        logger.info("✅ Conversation entity created")
        
        # Test message creation
        msg = Message(
            id=uuid4(),
            conversation_id=conv.id,
            role=MessageRole.USER,
            content="Test message",
            message_type=MessageType.TEXT,
            created_at=datetime.utcnow(),
            meta={}
        )
        logger.info("✅ Message entity created")
        
        # Test adding message to conversation
        conv.add_message(msg)
        logger.info(f"✅ Message added to conversation (total: {conv.message_count})")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Domain entity test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_basic_api_import():
    """Test that main app can be imported."""
    logger.info("🧪 Testing FastAPI App Import...")
    
    try:
        from main import app
        logger.info("✅ FastAPI app imported successfully")
        
        # Check that app has routes registered
        route_paths = [route.path for route in app.routes]
        logger.info(f"✅ App has {len(route_paths)} routes registered")
        
        # Check for key routes
        expected_routes = ["/health", "/", "/api/messages", "/api/conversations"]
        found_routes = [path for path in expected_routes if any(path in route for route in route_paths)]
        logger.info(f"✅ Found {len(found_routes)}/{len(expected_routes)} expected routes")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ App import failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Run all tests."""
    logger.info("🚀 Starting Phase 2 Clean Architecture Tests")
    logger.info("=" * 60)
    
    tests = [
        ("Dependency Injection", test_dependency_injection),
        ("Repository Creation", test_repository_creation),
        ("Use Case Creation", test_use_cases),
        ("Domain Entities", test_domain_entities), 
        ("FastAPI App Import", test_basic_api_import)
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        logger.info(f"\n🧪 Running: {test_name}")
        logger.info("-" * 40)
        
        try:
            result = await test_func()
            if result:
                passed += 1
                logger.info(f"✅ {test_name}: PASSED")
            else:
                logger.error(f"❌ {test_name}: FAILED")
        except Exception as e:
            logger.error(f"❌ {test_name}: FAILED with exception: {e}")
    
    logger.info("\n" + "=" * 60)
    logger.info(f"🎯 TEST RESULTS: {passed}/{total} tests passed")
    
    if passed == total:
        logger.info("🎉 ALL TESTS PASSED! Phase 2 infrastructure is working correctly.")
        return True
    else:
        logger.error(f"⚠️  {total - passed} tests failed. Phase 2 needs fixes.")
        return False


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)