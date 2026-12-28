"""
Advanced Conversation Batch Management

Provides smarter batch analysis strategies beyond the basic "analyze unanalyzed" approach.
"""

from fastapi import APIRouter, BackgroundTasks, Query, HTTPException
from typing import Dict, Optional, List, Tuple
from datetime import datetime, timedelta
from models import engine
from sqlalchemy import text
import asyncio

from apps.conversation_intelligence import ConversationIntelligenceService

router = APIRouter(prefix="/api/analytics/conversation-batch")


def _theme_filter(themes: List[str]) -> Tuple[str, Dict[str, str]]:
    """SQL fragment + bound params for "content mentions any of these themes".

    Themes come from the query string; they must stay out of the SQL text.
    """
    if not themes:
        return "", {}
    clauses = " OR ".join(f"m.content ILIKE :theme{i}" for i in range(len(themes)))
    return f"AND ({clauses})", {f"theme{i}": f"%{t}%" for i, t in enumerate(themes)}


@router.post("/batch-analyze-smart")
async def smart_batch_analyze(
    background_tasks: BackgroundTasks,
    limit: int = Query(20, ge=1, le=200, description="Number of conversations to analyze"),
    strategy: str = Query("newest_first", regex="^(newest_first|oldest_first|random|high_activity|recent_activity)$", description="Analysis strategy"),
    skip_existing: bool = Query(True, description="Skip already analyzed conversations"),
    force_reanalyze: bool = Query(False, description="Re-analyze even if already done")
) -> Dict:
    """
    Smart batch analysis with different strategies:
    
    - newest_first: Start with most recent conversations
    - oldest_first: Start with oldest unanalyzed conversations  
    - random: Random selection for diverse sampling
    - high_activity: Conversations with most messages first
    - recent_activity: Recently active conversations
    """
    
    def get_conversations_by_strategy(strategy: str, limit: int, skip_existing: bool) -> List[Dict]:
        """Get conversations based on the selected strategy."""
        
        base_condition = ""
        if skip_existing and not force_reanalyze:
            base_condition = "WHERE analyzed_at IS NULL"
        elif force_reanalyze:
            base_condition = ""  # Analyze all
        else:
            base_condition = "WHERE analyzed_at IS NULL"
        
        strategy_queries = {
            "newest_first": f"""
                SELECT c.id, c.session_id, c.created_at
                FROM conversations c
                {base_condition}
                ORDER BY c.created_at DESC
                LIMIT :limit
            """,
            
            "oldest_first": f"""
                SELECT c.id, c.session_id, c.created_at  
                FROM conversations c
                {base_condition}
                ORDER BY c.created_at ASC
                LIMIT :limit
            """,
            
            "random": f"""
                SELECT c.id, c.session_id, c.created_at
                FROM conversations c
                {base_condition}
                ORDER BY RANDOM()
                LIMIT :limit
            """,
            
            "high_activity": f"""
                SELECT c.id, c.session_id, c.created_at, COUNT(m.id) as message_count
                FROM conversations c
                LEFT JOIN messages m ON c.id = m.conversation_id
                {base_condition}
                GROUP BY c.id, c.session_id, c.created_at
                HAVING COUNT(m.id) > 2  -- Only conversations with substantial content
                ORDER BY COUNT(m.id) DESC, c.created_at DESC
                LIMIT :limit
            """,
            
            "recent_activity": f"""
                SELECT c.id, c.session_id, c.created_at
                FROM conversations c
                {base_condition}
                  AND c.created_at >= NOW() - INTERVAL '7 days'
                ORDER BY c.created_at DESC
                LIMIT :limit
            """
        }
        
        query = strategy_queries.get(strategy, strategy_queries["newest_first"])
        
        with engine.connect() as conn:
            result = conn.execute(text(query), {"limit": limit})
            return [
                {
                    "id": row.id, 
                    "session_id": row.session_id,
                    "created_at": row.created_at
                } 
                for row in result
            ]
    
    def run_batch_analysis():
        """Background task for smart batch analysis."""
        async def process():
            service = ConversationIntelligenceService()
            
            # Get conversations using selected strategy
            conversations = get_conversations_by_strategy(strategy, limit, skip_existing)
            
            if not conversations:
                result = {
                    "total_found": 0,
                    "processed": 0,
                    "errors": 0,
                    "strategy": strategy,
                    "message": "No conversations found matching criteria"
                }
            else:
                result = {
                    "total_found": len(conversations),
                    "processed": 0,
                    "errors": 0,
                    "strategy": strategy,
                    "analyses": []
                }
                
                print(f"🧠 Smart Batch Analysis ({strategy}):")
                print(f"   📊 Found: {len(conversations)} conversations")
                
                for conv in conversations:
                    try:
                        analysis = await service.analyze_conversation(conv["id"])
                        
                        if "error" not in analysis:
                            result["processed"] += 1
                            result["analyses"].append({
                                "conversation_id": str(conv["id"]),
                                "session_id": conv["session_id"],
                                "summary": analysis.get("summary", "")[:100] + "...",
                                "theme_count": len(analysis.get("themes", []))
                            })
                        else:
                            result["errors"] += 1
                            
                    except Exception as e:
                        result["errors"] += 1
                        print(f"❌ Error analyzing {conv['id']}: {e}")
                
                print(f"   ✅ Processed: {result['processed']} successfully")
                print(f"   ❌ Errors: {result['errors']}")
            
            # Save detailed results
            import json
            with open("/tmp/smart_batch_analysis_result.json", "w") as f:
                json.dump({
                    "timestamp": datetime.utcnow().isoformat(),
                    "strategy": strategy,
                    "result": result
                }, f, indent=2, default=str)
        
        # Run the async function
        asyncio.run(process())
    
    # Start background task
    background_tasks.add_task(run_batch_analysis)
    
    return {
        "status": "started",
        "strategy": strategy,
        "limit": limit,
        "skip_existing": skip_existing,
        "force_reanalyze": force_reanalyze,
        "message": f"Smart batch analysis ({strategy}) of up to {limit} conversations started",
        "check_progress": "Monitor logs or check /tmp/smart_batch_analysis_result.json",
        "timestamp": datetime.utcnow().isoformat()
    }


@router.post("/batch-analyze-range")  
async def batch_analyze_date_range(
    background_tasks: BackgroundTasks,
    start_date: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end_date: str = Query(..., description="End date (YYYY-MM-DD)"),
    limit: int = Query(50, ge=1, le=200, description="Max conversations per batch")
) -> Dict:
    """
    Analyze conversations from a specific date range.
    Perfect for processing historical data systematically.
    """
    
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)  # Include full end day
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
    
    def run_range_analysis():
        """Background task for date range analysis."""
        async def process():
            service = ConversationIntelligenceService()
            
            # Get conversations in date range
            with engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT c.id, c.session_id, c.created_at
                        FROM conversations c
                        WHERE c.created_at >= :start_date 
                          AND c.created_at < :end_date
                          AND (c.analyzed_at IS NULL OR c.analyzed_at < c.created_at)
                        ORDER BY c.created_at ASC
                        LIMIT :limit
                    """),
                    {
                        "start_date": start_dt,
                        "end_date": end_dt,
                        "limit": limit
                    }
                )
                
                conversations = [
                    {"id": row.id, "session_id": row.session_id, "created_at": row.created_at}
                    for row in result
                ]
            
            if not conversations:
                print(f"🧠 No conversations found in range {start_date} to {end_date}")
                return
            
            print(f"🧠 Date Range Analysis ({start_date} to {end_date}):")
            print(f"   📊 Found: {len(conversations)} conversations")
            
            processed = 0
            errors = 0
            
            for conv in conversations:
                try:
                    analysis = await service.analyze_conversation(conv["id"])
                    if "error" not in analysis:
                        processed += 1
                    else:
                        errors += 1
                        
                except Exception as e:
                    errors += 1
                    print(f"❌ Error analyzing {conv['id']}: {e}")
            
            print(f"   ✅ Processed: {processed} successfully")
            print(f"   ❌ Errors: {errors}")
            
            # Save results
            import json
            with open("/tmp/date_range_analysis_result.json", "w") as f:
                json.dump({
                    "timestamp": datetime.utcnow().isoformat(),
                    "date_range": {"start": start_date, "end": end_date},
                    "total_found": len(conversations),
                    "processed": processed,
                    "errors": errors
                }, f, indent=2, default=str)
        
        asyncio.run(process())
    
    # Start background task
    background_tasks.add_task(run_range_analysis)
    
    return {
        "status": "started",
        "date_range": {"start": start_date, "end": end_date},
        "limit": limit,
        "message": f"Date range analysis for {start_date} to {end_date} started",
        "check_progress": "Monitor logs or check /tmp/date_range_analysis_result.json",
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/batch-status")
async def get_batch_analysis_status() -> Dict:
    """
    Get status of recent batch analysis operations.
    """
    
    try:
        # Read latest batch results
        import json
        import os
        
        status_files = [
            ("/tmp/smart_batch_analysis_result.json", "smart_batch"),
            ("/tmp/date_range_analysis_result.json", "date_range"),
            ("/tmp/batch_analysis_result.json", "basic_batch")
        ]
        
        recent_operations = []
        
        for file_path, operation_type in status_files:
            if os.path.exists(file_path):
                try:
                    with open(file_path, "r") as f:
                        data = json.load(f)
                        data["operation_type"] = operation_type
                        recent_operations.append(data)
                except Exception as e:
                    print(f"Error reading {file_path}: {e}")
        
        # Sort by timestamp (most recent first)
        recent_operations.sort(
            key=lambda x: x.get("timestamp", ""), 
            reverse=True
        )
        
        # Get current analysis stats
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT 
                        COUNT(*) as total,
                        COUNT(analyzed_at) as analyzed,
                        COUNT(CASE WHEN analyzed_at >= NOW() - INTERVAL '1 hour' THEN 1 END) as analyzed_last_hour,
                        COUNT(CASE WHEN analyzed_at >= NOW() - INTERVAL '24 hours' THEN 1 END) as analyzed_last_24h
                    FROM conversations
                """)
            ).first()
        
        return {
            "success": True,
            "current_stats": {
                "total_conversations": result.total,
                "analyzed_conversations": result.analyzed,
                "analyzed_last_hour": result.analyzed_last_hour,
                "analyzed_last_24h": result.analyzed_last_24h,
                "analysis_coverage_percent": round((result.analyzed / result.total * 100), 2) if result.total > 0 else 0
            },
            "recent_operations": recent_operations[:5],  # Last 5 operations
            "timestamp": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "timestamp": datetime.utcnow().isoformat()
        }


@router.post("/analyze-priority-conversations")
async def analyze_priority_conversations(
    background_tasks: BackgroundTasks,
    priority_themes: List[str] = Query([], description="Prioritize conversations likely to contain these themes"),
    min_messages: int = Query(3, description="Minimum number of messages in conversation"),
    limit: int = Query(30, ge=1, le=100, description="Number of conversations to analyze")
) -> Dict:
    """
    Analyze conversations that are likely to be most interesting/valuable.
    
    Uses heuristics to prioritize:
    - Conversations with more messages (more content)
    - Conversations with keywords related to priority themes
    - Recent conversations with user engagement
    """
    
    def run_priority_analysis():
        """Background task for priority conversation analysis."""
        async def process():
            service = ConversationIntelligenceService()
            
            # Build smart query to find priority conversations
            theme_conditions, theme_params = _theme_filter(priority_themes)
            
            query = text(f"""
                SELECT DISTINCT c.id, c.session_id, c.created_at, 
                       COUNT(m.id) as message_count,
                       MAX(LENGTH(m.content)) as max_message_length,
                       COUNT(CASE WHEN m.role = 'user' THEN 1 END) as user_messages
                FROM conversations c
                JOIN messages m ON c.id = m.conversation_id
                WHERE c.analyzed_at IS NULL
                  AND LENGTH(m.content) > 20  -- Substantial content only
                  {theme_conditions}
                GROUP BY c.id, c.session_id, c.created_at
                HAVING COUNT(m.id) >= :min_messages
                   AND COUNT(CASE WHEN m.role = 'user' THEN 1 END) > 0
                ORDER BY 
                    COUNT(m.id) DESC,  -- More messages = higher priority
                    MAX(LENGTH(m.content)) DESC,  -- Longer content = higher priority
                    c.created_at DESC  -- More recent = higher priority
                LIMIT :limit
            """)
            
            with engine.connect() as conn:
                result = conn.execute(query, {
                    "min_messages": min_messages,
                    "limit": limit,
                    **theme_params,
                })
                
                conversations = [
                    {
                        "id": row.id,
                        "session_id": row.session_id, 
                        "created_at": row.created_at,
                        "message_count": row.message_count,
                        "max_message_length": row.max_message_length,
                        "user_messages": row.user_messages
                    }
                    for row in result
                ]
            
            if not conversations:
                print("🧠 No priority conversations found matching criteria")
                return
            
            print(f"🧠 Priority Analysis:")
            print(f"   📊 Found: {len(conversations)} high-value conversations")
            if priority_themes:
                print(f"   🎯 Themes: {', '.join(priority_themes)}")
            
            processed = 0
            errors = 0
            valuable_analyses = []
            
            for conv in conversations:
                try:
                    analysis = await service.analyze_conversation(conv["id"])
                    
                    if "error" not in analysis:
                        processed += 1
                        valuable_analyses.append({
                            "conversation_id": str(conv["id"]),
                            "message_count": conv["message_count"],
                            "themes": analysis.get("themes", []),
                            "summary_preview": analysis.get("summary", "")[:100] + "..."
                        })
                    else:
                        errors += 1
                        
                except Exception as e:
                    errors += 1
                    print(f"❌ Error analyzing priority conversation {conv['id']}: {e}")
            
            print(f"   ✅ Processed: {processed} high-value conversations")
            print(f"   ❌ Errors: {errors}")
            
            # Save valuable results
            import json
            with open("/tmp/priority_analysis_result.json", "w") as f:
                json.dump({
                    "timestamp": datetime.utcnow().isoformat(),
                    "priority_themes": priority_themes,
                    "min_messages": min_messages,
                    "total_found": len(conversations),
                    "processed": processed,
                    "errors": errors,
                    "valuable_analyses": valuable_analyses
                }, f, indent=2, default=str)
        
        asyncio.run(process())
    
    # Start background task
    background_tasks.add_task(run_priority_analysis)
    
    return {
        "status": "started",
        "priority_themes": priority_themes,
        "min_messages": min_messages,
        "limit": limit,
        "message": f"Priority analysis of {limit} high-value conversations started",
        "check_progress": "Monitor logs or check /tmp/priority_analysis_result.json",
        "timestamp": datetime.utcnow().isoformat()
    }