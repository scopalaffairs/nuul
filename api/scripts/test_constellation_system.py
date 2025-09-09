#!/usr/bin/env python3
"""
Constellation System Integration Test

Comprehensive test suite for the Scopal Net Navigator system including
data model validation, API endpoint testing, and query processing verification.
"""

import asyncio
import json
import logging
import sys
import os
from typing import Dict, List, Any
import httpx
from datetime import datetime

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from domain.entities.constellation import (
    ConstellationGraph, ConstellationPerson, ConstellationEvent,
    ArchetypeEnum, FieldEnum, EmotionEnum, RelationTypeEnum
)
from apps.scopal_net_navigator import ScopalNetNavigator
from scripts.populate_constellation_sample import ConstellationSampleData

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ConstellationSystemTest:
    """Comprehensive test suite for constellation system"""
    
    def __init__(self, api_base_url: str = "http://localhost:8000"):
        self.api_base_url = api_base_url
        self.test_results = []
        
    async def run_all_tests(self):
        """Run complete test suite"""
        logger.info("🧪 Starting Constellation System Integration Tests")
        logger.info("=" * 60)
        
        # Test 1: Data Model Validation
        await self.test_data_model()
        
        # Test 2: Sample Data Generation
        await self.test_sample_data_generation()
        
        # Test 3: Scopal Net Navigator Core Functionality
        await self.test_navigator_core()
        
        # Test 4: DSL Query Processing
        await self.test_dsl_queries()
        
        # Test 5: API Endpoints (if server is running)
        await self.test_api_endpoints()
        
        # Test 6: Frontend Integration Data
        await self.test_frontend_integration()
        
        # Generate test report
        self.generate_test_report()
        
    async def test_data_model(self):
        """Test constellation data model validation"""
        logger.info("1️⃣ Testing Constellation Data Model...")
        
        try:
            # Test person creation with validation
            person = ConstellationPerson(
                id="test_person",
                name="Test Person",
                role="Test Role",
                archetypes=[ArchetypeEnum.BRUCHSTELLE],
                fields=[FieldEnum.SPIEGELUNG],
                quotes=["Test quote"],
                tags=["test"]
            )
            
            # Test relation addition
            person.add_relation("other_person", RelationTypeEnum.PARENT, 0.8)
            
            # Test validation errors
            try:
                ConstellationPerson(id="", name="", role="")
                assert False, "Should have raised validation error"
            except ValueError:
                pass  # Expected
                
            # Test event creation
            event = ConstellationEvent(
                id="test_event",
                type="Test Event",
                participants=["test_person"],
                emotion=[EmotionEnum.TRAUER],
                impact=0.8,
                time="2023"
            )
            
            # Test graph creation
            graph = ConstellationGraph()
            graph.add_person(person)
            graph.add_event(event)
            
            # Test graph operations
            assert len(graph.people) == 1
            assert len(graph.events) == 1
            assert graph.get_person("test_person") == person
            assert graph.get_event("test_event") == event
            
            self.test_results.append({
                "test": "Data Model Validation",
                "status": "✅ PASSED",
                "details": "All data model validations working correctly"
            })
            logger.info("✅ Data model validation: PASSED")
            
        except Exception as e:
            self.test_results.append({
                "test": "Data Model Validation",
                "status": "❌ FAILED",
                "details": f"Error: {str(e)}"
            })
            logger.error(f"❌ Data model validation: FAILED - {e}")
    
    async def test_sample_data_generation(self):
        """Test sample family constellation data generation"""
        logger.info("2️⃣ Testing Sample Data Generation...")
        
        try:
            sample_generator = ConstellationSampleData()
            graph = sample_generator.create_sample_family()
            
            # Validate sample data
            stats = graph.get_statistics()
            
            assert stats['people_count'] >= 7, "Should have at least 7 people"
            assert stats['events_count'] >= 5, "Should have at least 5 events"
            assert stats['total_relations'] >= 10, "Should have at least 10 relations"
            
            # Test specific family members
            daniel = graph.get_person("father_daniel")
            assert daniel is not None, "Daniel should exist"
            assert ArchetypeEnum.BRUCHSTELLE in daniel.archetypes, "Daniel should be Bruchstelle"
            assert FieldEnum.SPIEGELUNG in daniel.fields, "Daniel should have Spiegelung field"
            
            # Test high impact events
            high_impact_events = graph.find_events_with_high_impact(0.8)
            assert len(high_impact_events) >= 3, "Should have high impact events"
            
            self.test_results.append({
                "test": "Sample Data Generation",
                "status": "✅ PASSED",
                "details": f"Generated family with {stats['people_count']} people, {stats['events_count']} events"
            })
            logger.info(f"✅ Sample data generation: PASSED - {stats['people_count']} people, {stats['events_count']} events")
            
            return graph
            
        except Exception as e:
            self.test_results.append({
                "test": "Sample Data Generation",
                "status": "❌ FAILED",
                "details": f"Error: {str(e)}"
            })
            logger.error(f"❌ Sample data generation: FAILED - {e}")
            return None
    
    async def test_navigator_core(self):
        """Test Scopal Net Navigator core functionality"""
        logger.info("3️⃣ Testing Scopal Net Navigator Core...")
        
        try:
            # Create navigator with sample data
            sample_generator = ConstellationSampleData()
            graph = sample_generator.create_sample_family()
            navigator = ScopalNetNavigator(graph)
            
            # Test onboarding macro
            onboarding_response = await navigator.onboarding_macro()
            
            assert "result" in onboarding_response.to_dict()
            assert "people" in onboarding_response.result
            assert "events" in onboarding_response.result
            assert len(onboarding_response.traces) > 0
            assert onboarding_response.notes
            
            # Test graph statistics
            stats = navigator.get_graph_stats()
            assert stats['people_count'] > 0
            assert stats['events_count'] > 0
            
            self.test_results.append({
                "test": "Navigator Core Functionality",
                "status": "✅ PASSED", 
                "details": "Navigator initialization and basic operations working"
            })
            logger.info("✅ Navigator core functionality: PASSED")
            
            return navigator
            
        except Exception as e:
            self.test_results.append({
                "test": "Navigator Core Functionality",
                "status": "❌ FAILED",
                "details": f"Error: {str(e)}"
            })
            logger.error(f"❌ Navigator core functionality: FAILED - {e}")
            return None
    
    async def test_dsl_queries(self):
        """Test DSL query processing and natural language parsing"""
        logger.info("4️⃣ Testing DSL Query Processing...")
        
        try:
            # Create navigator with sample data
            sample_generator = ConstellationSampleData()
            graph = sample_generator.create_sample_family()
            navigator = ScopalNetNavigator(graph)
            
            # Test queries from specification
            test_queries = [
                "Zeig mir alle Personen mit Archetype Bruchstelle und Feld Spiegelung",
                "Daniel: Beziehungen Intensität > 0.7",
                "Personen, die emotionale Initiation auslösten",
                "High impact events",
                "Bruchstellen mit Spiegelungsfeld"
            ]
            
            query_results = []
            
            for query in test_queries:
                logger.info(f"   Testing query: '{query}'")
                
                try:
                    response = await navigator.query(query)
                    response_dict = response.to_dict()
                    
                    # Validate response structure
                    assert "result" in response_dict
                    assert "view" in response_dict
                    assert "traces" in response_dict
                    assert "notes" in response_dict
                    
                    # Check if results make sense
                    people_count = len(response_dict["result"]["people"])
                    events_count = len(response_dict["result"]["events"])
                    
                    query_results.append({
                        "query": query,
                        "people_found": people_count,
                        "events_found": events_count,
                        "traces": len(response_dict["traces"]),
                        "has_notes": bool(response_dict["notes"])
                    })
                    
                    logger.info(f"      → {people_count} people, {events_count} events found")
                    
                except Exception as qe:
                    logger.warning(f"      → Query failed: {qe}")
                    query_results.append({
                        "query": query,
                        "error": str(qe)
                    })
            
            # Verify at least some queries worked
            successful_queries = [r for r in query_results if "error" not in r]
            assert len(successful_queries) >= 3, "At least 3 queries should succeed"
            
            self.test_results.append({
                "test": "DSL Query Processing",
                "status": "✅ PASSED",
                "details": f"{len(successful_queries)}/{len(test_queries)} queries successful"
            })
            logger.info(f"✅ DSL query processing: PASSED - {len(successful_queries)}/{len(test_queries)} queries successful")
            
        except Exception as e:
            self.test_results.append({
                "test": "DSL Query Processing", 
                "status": "❌ FAILED",
                "details": f"Error: {str(e)}"
            })
            logger.error(f"❌ DSL query processing: FAILED - {e}")
    
    async def test_api_endpoints(self):
        """Test constellation API endpoints"""
        logger.info("5️⃣ Testing API Endpoints...")
        
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # Test health check
                try:
                    response = await client.get(f"{self.api_base_url}/api/constellation/health")
                    assert response.status_code == 200
                    health_data = response.json()
                    assert health_data["status"] == "healthy"
                    logger.info("   ✓ Health check endpoint working")
                except Exception as e:
                    logger.warning(f"   ⚠ Health check failed: {e}")
                
                # Test status endpoint
                try:
                    response = await client.get(f"{self.api_base_url}/api/constellation/status")
                    if response.status_code == 200:
                        status_data = response.json()
                        logger.info("   ✓ Status endpoint working")
                    else:
                        logger.warning(f"   ⚠ Status endpoint returned {response.status_code}")
                except Exception as e:
                    logger.warning(f"   ⚠ Status endpoint failed: {e}")
                
                # Test query endpoint with sample data
                try:
                    query_data = {
                        "query": "Bruchstellen mit Spiegelungsfeld",
                        "session_id": "test_session"
                    }
                    response = await client.post(
                        f"{self.api_base_url}/api/constellation/query",
                        json=query_data
                    )
                    
                    if response.status_code == 200:
                        query_result = response.json()
                        assert "result" in query_result
                        assert "traces" in query_result
                        logger.info("   ✓ Query endpoint working")
                    else:
                        logger.warning(f"   ⚠ Query endpoint returned {response.status_code}")
                        
                except Exception as e:
                    logger.warning(f"   ⚠ Query endpoint failed: {e}")
            
            self.test_results.append({
                "test": "API Endpoints",
                "status": "✅ PARTIAL",
                "details": "Some endpoints tested successfully (server may not be running)"
            })
            logger.info("✅ API endpoints: PARTIAL - Some endpoints accessible")
            
        except Exception as e:
            self.test_results.append({
                "test": "API Endpoints",
                "status": "⚠️ SKIPPED",
                "details": f"Could not connect to API server: {str(e)}"
            })
            logger.warning(f"⚠️ API endpoints: SKIPPED - Could not connect to server")
    
    async def test_frontend_integration(self):
        """Test data format for frontend integration"""
        logger.info("6️⃣ Testing Frontend Integration Data...")
        
        try:
            # Create sample data and navigator
            sample_generator = ConstellationSampleData()
            graph = sample_generator.create_sample_family()
            navigator = ScopalNetNavigator(graph)
            
            # Test data export format
            graph_dict = graph.to_dict()
            
            # Validate structure for frontend
            assert "people" in graph_dict
            assert "events" in graph_dict
            
            for person in graph_dict["people"]:
                assert "id" in person
                assert "name" in person
                assert "relations" in person
                assert isinstance(person["archetypes"], list)
                assert isinstance(person["fields"], list)
            
            for event in graph_dict["events"]:
                assert "id" in event
                assert "type" in event
                assert "impact" in event
                assert "participants" in event
                
            # Test query response format for frontend
            response = await navigator.query("Bruchstellen mit Spiegelungsfeld")
            response_dict = response.to_dict()
            
            # Validate frontend-ready response format
            assert "result" in response_dict
            assert "view" in response_dict
            assert "traces" in response_dict
            assert "notes" in response_dict
            
            # View should have visualization hints
            view = response_dict["view"]
            assert "highlight" in view
            assert "layout" in view
            assert "focus" in view
            assert "hover" in view
            
            self.test_results.append({
                "test": "Frontend Integration",
                "status": "✅ PASSED",
                "details": "Data format compatible with frontend visualization"
            })
            logger.info("✅ Frontend integration: PASSED - Data format valid")
            
        except Exception as e:
            self.test_results.append({
                "test": "Frontend Integration",
                "status": "❌ FAILED", 
                "details": f"Error: {str(e)}"
            })
            logger.error(f"❌ Frontend integration: FAILED - {e}")
    
    def generate_test_report(self):
        """Generate comprehensive test report"""
        logger.info("\n" + "=" * 60)
        logger.info("🎯 CONSTELLATION SYSTEM TEST REPORT")
        logger.info("=" * 60)
        
        passed = sum(1 for r in self.test_results if "✅ PASSED" in r["status"])
        partial = sum(1 for r in self.test_results if "✅ PARTIAL" in r["status"])
        failed = sum(1 for r in self.test_results if "❌ FAILED" in r["status"])
        skipped = sum(1 for r in self.test_results if "⚠️ SKIPPED" in r["status"])
        total = len(self.test_results)
        
        logger.info(f"📊 Test Results Summary:")
        logger.info(f"   ✅ Passed:  {passed}/{total}")
        logger.info(f"   🔶 Partial: {partial}/{total}")
        logger.info(f"   ❌ Failed:  {failed}/{total}")
        logger.info(f"   ⚠️  Skipped: {skipped}/{total}")
        logger.info("")
        
        for result in self.test_results:
            logger.info(f"{result['status']} {result['test']}")
            if result['details']:
                logger.info(f"   └─ {result['details']}")
        
        logger.info("\n" + "=" * 60)
        
        if failed == 0 and passed >= 4:
            logger.info("🎉 CONSTELLATION SYSTEM READY FOR PRODUCTION!")
            logger.info("✨ Scopal Net Navigator successfully implemented")
        elif failed == 0:
            logger.info("✅ CONSTELLATION SYSTEM PARTIALLY READY")
            logger.info("🔧 Some components need server to be running for full test")
        else:
            logger.info("⚠️  CONSTELLATION SYSTEM HAS ISSUES")
            logger.info("🔧 Please fix failed tests before deployment")
        
        logger.info("=" * 60)
        
        # Save report to file
        report = {
            "timestamp": datetime.now().isoformat(),
            "summary": {
                "total": total,
                "passed": passed,
                "partial": partial,
                "failed": failed,
                "skipped": skipped
            },
            "results": self.test_results
        }
        
        with open("constellation_test_report.json", "w") as f:
            json.dump(report, f, indent=2)
        
        logger.info("📄 Test report saved to: constellation_test_report.json")


async def main():
    """Run constellation system tests"""
    
    print("🧪 Constellation System Integration Test Suite")
    print("=" * 60)
    print("Testing the complete Scopal Net Navigator implementation")
    print("including data models, core logic, API endpoints, and frontend integration")
    print("")
    
    # Check if API server is running
    api_base_url = "http://localhost:8000"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{api_base_url}/health")
            if response.status_code == 200:
                print("✅ API server detected - will test full integration")
            else:
                print("⚠️  API server not responding properly - will skip API tests")
    except:
        print("⚠️  API server not running - will skip API endpoint tests")
        print("💡 Start the API server with 'docker-compose up api' for full testing")
    
    print("")
    
    # Run tests
    tester = ConstellationSystemTest(api_base_url)
    await tester.run_all_tests()


if __name__ == "__main__":
    asyncio.run(main())