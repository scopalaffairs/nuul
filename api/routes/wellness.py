"""
Wellness Analytics - InsightTimer Integration
Minimal endpoint for wellness tracking data import and analysis.
"""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from typing import List, Optional, Dict, Any
import pandas as pd
import io
from datetime import datetime, timedelta
from pydantic import BaseModel
from sqlalchemy.orm import Session
from models import get_db, WellnessSession as WellnessSessionModel

router = APIRouter(prefix="/api/wellness", tags=["wellness"])

class WellnessSession(BaseModel):
    """Wellness session data model"""
    started_at: datetime
    duration_minutes: int
    activity: str
    preset: Optional[str] = None

class WellnessStats(BaseModel):
    """Wellness statistics response"""
    total_sessions: int
    total_minutes: int
    activity_breakdown: Dict[str, int]
    weekly_consistency: int
    average_session_length: float
    longest_streak: int

@router.post("/upload")
async def upload_insight_timer_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Upload and parse InsightTimer CSV export"""
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="Only CSV files are supported")
    
    try:
        # Read CSV content
        content = await file.read()
        df = pd.read_csv(io.StringIO(content.decode('utf-8')))
        
        # Validate CSV structure
        required_columns = ['Started At', 'Duration', 'Activity']
        if not all(col in df.columns for col in required_columns):
            raise HTTPException(
                status_code=400, 
                detail=f"CSV must contain columns: {required_columns}"
            )
        
        # Parse and store sessions (with duplicate checking)
        sessions_added = 0
        sessions_skipped = 0
        
        for _, row in df.iterrows():
            try:
                # Parse duration (format: "0:17:0" -> minutes)
                duration_str = row['Duration']
                if isinstance(duration_str, str):
                    time_parts = duration_str.split(':')
                    if len(time_parts) == 3:
                        hours, minutes, seconds = map(int, time_parts)
                        total_minutes = hours * 60 + minutes + (seconds / 60)
                    else:
                        continue
                else:
                    continue
                
                # Parse date
                started_at = pd.to_datetime(row['Started At']).to_pydatetime()
                
                # Check if session already exists (same time + activity + duration)
                existing_session = db.query(WellnessSessionModel).filter(
                    WellnessSessionModel.started_at == started_at,
                    WellnessSessionModel.activity == row['Activity'],
                    WellnessSessionModel.duration_minutes == int(total_minutes)
                ).first()
                
                if existing_session:
                    sessions_skipped += 1
                    continue  # Skip duplicate
                
                # Create database model
                session_model = WellnessSessionModel(
                    started_at=started_at,
                    duration_minutes=int(total_minutes),
                    activity=row['Activity'],
                    preset=row.get('Preset', '') if pd.notna(row.get('Preset')) else None
                )
                
                # Add to database
                db.add(session_model)
                sessions_added += 1
                
            except Exception as e:
                print(f"Error processing row: {e}")
                continue  # Skip malformed rows
        
        # Commit all new sessions
        db.commit()
        
        # Get total sessions count from database
        total_sessions = db.query(WellnessSessionModel).count()
        
        return {
            "status": "success", 
            "sessions_imported": sessions_added,
            "sessions_skipped": sessions_skipped,
            "total_sessions": total_sessions,
            "message": f"Imported {sessions_added} new sessions, skipped {sessions_skipped} duplicates"
        }
        
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to process CSV: {str(e)}")

@router.get("/stats", response_model=WellnessStats)
async def get_wellness_stats(db: Session = Depends(get_db)):
    """Get comprehensive wellness statistics"""
    # Get all sessions from database
    sessions = db.query(WellnessSessionModel).all()
    
    if not sessions:
        return WellnessStats(
            total_sessions=0,
            total_minutes=0,
            activity_breakdown={},
            weekly_consistency=0,
            average_session_length=0,
            longest_streak=0
        )
    
    # Calculate stats
    total_sessions = len(sessions)
    total_minutes = sum(session.duration_minutes for session in sessions)
    
    # Activity breakdown
    activity_breakdown = {}
    for session in sessions:
        activity = session.activity
        activity_breakdown[activity] = activity_breakdown.get(activity, 0) + 1
    
    # Weekly consistency (sessions in last 7 days)
    week_ago = datetime.now() - timedelta(days=7)
    weekly_sessions = [s for s in sessions if s.started_at >= week_ago]
    weekly_consistency = len(weekly_sessions)
    
    # Average session length
    average_session_length = total_minutes / total_sessions if total_sessions > 0 else 0
    
    # Longest streak (consecutive days with sessions)
    longest_streak = calculate_longest_streak(sessions)
    
    return WellnessStats(
        total_sessions=total_sessions,
        total_minutes=total_minutes,
        activity_breakdown=activity_breakdown,
        weekly_consistency=weekly_consistency,
        average_session_length=round(average_session_length, 1),
        longest_streak=longest_streak
    )

@router.get("/sessions")
async def get_sessions(
    activity: Optional[str] = None,
    days: int = 30,
    db: Session = Depends(get_db)
):
    """Get recent wellness sessions with optional filtering"""
    cutoff_date = datetime.now() - timedelta(days=days)
    
    # Query database with filters
    query = db.query(WellnessSessionModel).filter(WellnessSessionModel.started_at >= cutoff_date)
    
    if activity:
        query = query.filter(WellnessSessionModel.activity.ilike(f"%{activity}%"))
    
    # Sort by date (newest first)
    filtered_sessions = query.order_by(WellnessSessionModel.started_at.desc()).all()
    
    return {
        "sessions": [
            {
                "date": session.started_at.strftime("%Y-%m-%d"),
                "time": session.started_at.strftime("%H:%M"),
                "duration": session.duration_minutes,
                "activity": session.activity,
                "preset": session.preset
            }
            for session in filtered_sessions
        ],
        "count": len(filtered_sessions)
    }

@router.get("/trends")
async def get_wellness_trends(days: int = 30, db: Session = Depends(get_db)):
    """Get wellness trends for visualization"""
    cutoff_date = datetime.now() - timedelta(days=days)
    recent_sessions = db.query(WellnessSessionModel).filter(
        WellnessSessionModel.started_at >= cutoff_date
    ).all()
    
    if not recent_sessions:
        return {
            "daily_minutes": [],
            "activity_distribution": {},
            "consistency_score": 0
        }
    
    # Group by day
    daily_data = {}
    for session in recent_sessions:
        date_key = session.started_at.strftime("%Y-%m-%d")
        if date_key not in daily_data:
            daily_data[date_key] = {"minutes": 0, "sessions": 0}
        daily_data[date_key]["minutes"] += session.duration_minutes
        daily_data[date_key]["sessions"] += 1
    
    # Create daily timeline
    daily_minutes = []
    for i in range(days):
        date = (datetime.now() - timedelta(days=days-1-i)).strftime("%Y-%m-%d")
        minutes = daily_data.get(date, {"minutes": 0})["minutes"]
        daily_minutes.append({"date": date, "minutes": minutes})
    
    # Activity distribution for pie chart
    activity_distribution = {}
    for session in recent_sessions:
        activity = session.activity
        if activity not in activity_distribution:
            activity_distribution[activity] = {"count": 0, "minutes": 0}
        activity_distribution[activity]["count"] += 1
        activity_distribution[activity]["minutes"] += session.duration_minutes
    
    # Consistency score (days with sessions / total days)
    days_with_sessions = len(daily_data)
    consistency_score = round((days_with_sessions / days) * 100, 1)
    
    return {
        "daily_minutes": daily_minutes,
        "activity_distribution": activity_distribution,
        "consistency_score": consistency_score,
        "period_days": days
    }

def calculate_longest_streak(sessions) -> int:
    """Calculate longest consecutive days streak"""
    if not sessions:
        return 0
    
    # Get unique session dates
    session_dates = set(
        session.started_at.date() 
        for session in sessions
    )
    
    if not session_dates:
        return 0
    
    # Sort dates
    sorted_dates = sorted(session_dates)
    
    # Find longest consecutive streak
    longest_streak = 1
    current_streak = 1
    
    for i in range(1, len(sorted_dates)):
        if (sorted_dates[i] - sorted_dates[i-1]).days == 1:
            current_streak += 1
            longest_streak = max(longest_streak, current_streak)
        else:
            current_streak = 1
    
    return longest_streak