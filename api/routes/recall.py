from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from apps.recall import recall
from models import get_db

router = APIRouter(prefix="/api")


class RecallRequest(BaseModel):
    text: str = Field(min_length=20, max_length=8000)
    source_message_id: Optional[UUID] = None
    limit: int = Field(10, ge=1, le=25)


# A plain `def`: FastAPI runs it in the threadpool, so the blocking DB calls do not stall other requests.
@router.post("/recall")
def recall_paragraph(body: RecallRequest, db: Session = Depends(get_db)):
    source = str(body.source_message_id) if body.source_message_id else None
    return recall(db, body.text, source, body.limit)
