"""
Background Task Service

Handles scheduling and execution of background processing tasks.
"""

import logging
import asyncio
from typing import Callable, Any, Dict
from datetime import datetime

from core.exceptions import ApplicationError


logger = logging.getLogger(__name__)


class BackgroundTaskService:
    """
    Service for managing background tasks.
    
    Provides a clean interface for scheduling background processing
    without tight coupling to specific implementations.
    """
    
    def __init__(self, event_bus=None):
        self.event_bus = event_bus
        self._tasks = {}
        
    async def schedule_classification(self, message_id: str) -> None:
        """
        Schedule message classification task.
        
        Args:
            message_id: ID of message to classify
        """
        try:
            logger.info(f"📋 Scheduling classification for message {message_id}")
            
            # For now, we'll use a placeholder implementation
            # In Phase 3, this would integrate with the actual classification service
            task_id = f"classify_{message_id}_{datetime.utcnow().timestamp()}"
            
            self._tasks[task_id] = {
                "type": "classification",
                "message_id": message_id,
                "scheduled_at": datetime.utcnow(),
                "status": "scheduled"
            }
            
            # Placeholder: In reality, this would trigger actual classification
            await self._simulate_classification(message_id, task_id)
            
        except Exception as e:
            logger.error(f"Failed to schedule classification for {message_id}: {e}")
            raise ApplicationError(f"Classification scheduling failed: {e}")
    
    async def schedule_clustering_update(self) -> None:
        """
        Schedule clustering update task.
        """
        try:
            logger.info("🔄 Scheduling clustering update")
            
            task_id = f"clustering_update_{datetime.utcnow().timestamp()}"
            
            self._tasks[task_id] = {
                "type": "clustering_update", 
                "scheduled_at": datetime.utcnow(),
                "status": "scheduled"
            }
            
            # Placeholder: In reality, this would trigger actual clustering
            await self._simulate_clustering_update(task_id)
            
        except Exception as e:
            logger.error(f"Failed to schedule clustering update: {e}")
            raise ApplicationError(f"Clustering scheduling failed: {e}")
    
    async def schedule_message_linking(self, message_id: str, content: str) -> None:
        """
        Schedule message linking analysis task.
        
        Args:
            message_id: ID of message to analyze for links
            content: Message content
        """
        try:
            logger.info(f"🔗 Scheduling linking analysis for message {message_id}")
            
            task_id = f"linking_{message_id}_{datetime.utcnow().timestamp()}"
            
            self._tasks[task_id] = {
                "type": "message_linking",
                "message_id": message_id,
                "content": content[:100] + "..." if len(content) > 100 else content,
                "scheduled_at": datetime.utcnow(),
                "status": "scheduled"
            }
            
            # Placeholder: In reality, this would trigger actual linking
            await self._simulate_message_linking(message_id, task_id)
            
        except Exception as e:
            logger.error(f"Failed to schedule linking for {message_id}: {e}")
            raise ApplicationError(f"Linking scheduling failed: {e}")
    
    async def schedule_insight_extraction(self, session_id: str) -> None:
        """
        Schedule insight extraction task.
        
        Args:
            session_id: Session to extract insights from
        """
        try:
            logger.info(f"💡 Scheduling insight extraction for session {session_id}")
            
            task_id = f"insights_{session_id}_{datetime.utcnow().timestamp()}"
            
            self._tasks[task_id] = {
                "type": "insight_extraction",
                "session_id": session_id,
                "scheduled_at": datetime.utcnow(),
                "status": "scheduled"
            }
            
            # Placeholder: In reality, this would trigger actual insight extraction
            await self._simulate_insight_extraction(session_id, task_id)
            
        except Exception as e:
            logger.error(f"Failed to schedule insight extraction for {session_id}: {e}")
            raise ApplicationError(f"Insight extraction scheduling failed: {e}")
    
    async def _simulate_classification(self, message_id: str, task_id: str) -> None:
        """Simulate classification task execution."""
        try:
            # Simulate processing time
            await asyncio.sleep(0.1)
            
            self._tasks[task_id]["status"] = "completed"
            self._tasks[task_id]["completed_at"] = datetime.utcnow()
            
            logger.debug(f"✅ Classification simulation completed for {message_id}")
            
        except Exception as e:
            self._tasks[task_id]["status"] = "failed"
            self._tasks[task_id]["error"] = str(e)
            logger.error(f"❌ Classification simulation failed for {message_id}: {e}")
    
    async def _simulate_clustering_update(self, task_id: str) -> None:
        """Simulate clustering update task execution."""
        try:
            # Simulate processing time
            await asyncio.sleep(0.1)
            
            self._tasks[task_id]["status"] = "completed"
            self._tasks[task_id]["completed_at"] = datetime.utcnow()
            
            logger.debug("✅ Clustering update simulation completed")
            
        except Exception as e:
            self._tasks[task_id]["status"] = "failed"
            self._tasks[task_id]["error"] = str(e)
            logger.error(f"❌ Clustering update simulation failed: {e}")
    
    async def _simulate_message_linking(self, message_id: str, task_id: str) -> None:
        """Simulate message linking task execution."""
        try:
            # Simulate processing time
            await asyncio.sleep(0.1)
            
            self._tasks[task_id]["status"] = "completed"
            self._tasks[task_id]["completed_at"] = datetime.utcnow()
            
            logger.debug(f"✅ Message linking simulation completed for {message_id}")
            
        except Exception as e:
            self._tasks[task_id]["status"] = "failed"
            self._tasks[task_id]["error"] = str(e)
            logger.error(f"❌ Message linking simulation failed for {message_id}: {e}")
    
    async def _simulate_insight_extraction(self, session_id: str, task_id: str) -> None:
        """Simulate insight extraction task execution."""
        try:
            # Simulate processing time
            await asyncio.sleep(0.1)
            
            self._tasks[task_id]["status"] = "completed"
            self._tasks[task_id]["completed_at"] = datetime.utcnow()
            
            logger.debug(f"✅ Insight extraction simulation completed for {session_id}")
            
        except Exception as e:
            self._tasks[task_id]["status"] = "failed"
            self._tasks[task_id]["error"] = str(e)
            logger.error(f"❌ Insight extraction simulation failed for {session_id}: {e}")
    
    def get_task_status(self, task_id: str) -> Dict[str, Any]:
        """
        Get status of a background task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task status information
        """
        return self._tasks.get(task_id, {"status": "not_found"})
    
    def get_all_tasks(self) -> Dict[str, Dict[str, Any]]:
        """
        Get status of all tasks.
        
        Returns:
            Dictionary of all task statuses
        """
        return self._tasks.copy()
    
    def get_task_stats(self) -> Dict[str, Any]:
        """
        Get statistics about background tasks.
        
        Returns:
            Task statistics
        """
        if not self._tasks:
            return {
                "total_tasks": 0,
                "by_status": {},
                "by_type": {}
            }
        
        # Count by status
        status_counts = {}
        type_counts = {}
        
        for task in self._tasks.values():
            status = task.get("status", "unknown")
            task_type = task.get("type", "unknown")
            
            status_counts[status] = status_counts.get(status, 0) + 1
            type_counts[task_type] = type_counts.get(task_type, 0) + 1
        
        return {
            "total_tasks": len(self._tasks),
            "by_status": status_counts,
            "by_type": type_counts,
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def clear_completed_tasks(self, older_than_hours: int = 24) -> int:
        """
        Clear completed tasks older than specified time.
        
        Args:
            older_than_hours: Clear tasks older than this many hours
            
        Returns:
            Number of tasks cleared
        """
        from datetime import timedelta
        
        cutoff_time = datetime.utcnow() - timedelta(hours=older_than_hours)
        tasks_to_remove = []
        
        for task_id, task in self._tasks.items():
            if (
                task.get("status") in ["completed", "failed"] and
                task.get("completed_at") and
                task["completed_at"] < cutoff_time
            ):
                tasks_to_remove.append(task_id)
        
        for task_id in tasks_to_remove:
            del self._tasks[task_id]
        
        if tasks_to_remove:
            logger.info(f"🧹 Cleared {len(tasks_to_remove)} old background tasks")
        
        return len(tasks_to_remove)


class EventBus:
    """
    Simple event bus for decoupled communication between components.
    """
    
    def __init__(self):
        self._handlers = {}
    
    def subscribe(self, event_type: str, handler: Callable) -> None:
        """Subscribe to an event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)
    
    async def publish(self, event_type: str, data: Any) -> None:
        """Publish an event to all subscribers."""
        if event_type in self._handlers:
            for handler in self._handlers[event_type]:
                try:
                    if asyncio.iscoroutinefunction(handler):
                        await handler(data)
                    else:
                        handler(data)
                except Exception as e:
                    logger.error(f"Event handler failed for {event_type}: {e}")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get event bus statistics."""
        return {
            "event_types": list(self._handlers.keys()),
            "total_handlers": sum(len(handlers) for handlers in self._handlers.values()),
            "handlers_by_type": {
                event_type: len(handlers) 
                for event_type, handlers in self._handlers.items()
            }
        }