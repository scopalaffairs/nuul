from typing import List, Optional
from uuid import UUID

from apps.interpretations import (
    Conflict,
    Invalid,
    NotFound,
    create_interpretation,
    get_view,
    parse_as_of,
    review_evidence,
)
from fastapi import APIRouter, Depends, HTTPException, Query
from models import get_db
from pydantic import BaseModel
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/interpretations")


class EvidenceInput(BaseModel):
    message_id: str
    stance: str
    revision_id: Optional[str] = None


class InterpretationInput(BaseModel):
    statement: str
    kind: str
    author: str = "user"
    evidence: List[EvidenceInput] = []
    replaces_id: Optional[str] = None


class ReviewInput(BaseModel):
    verdict: str
    revision_id: Optional[str] = None


def _uuid(value: str, resource: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {resource} ID format")


def _http_error(db: Session, err: Exception) -> HTTPException:
    db.rollback()
    if isinstance(err, NotFound):
        return HTTPException(status_code=404, detail=str(err))
    if isinstance(err, Conflict):
        return HTTPException(status_code=409, detail=err.detail)
    return HTTPException(status_code=400, detail=str(err))


@router.post("", response_model=dict, status_code=201)
async def create(payload: InterpretationInput, db: Session = Depends(get_db)):
    try:
        row = create_interpretation(
            db,
            statement=payload.statement,
            kind=payload.kind,
            author=payload.author,
            evidence=[e.model_dump() for e in payload.evidence],
            replaces_id=payload.replaces_id,
        )
        db.commit()
        return get_view(db, row.id)
    except (Invalid, Conflict) as err:
        raise _http_error(db, err)


@router.get("/{interpretation_id}", response_model=dict)
async def read(
    interpretation_id: str,
    as_of: Optional[str] = Query(None, description="ISO timestamp: evaluate against the note versions of that time"),
    db: Session = Depends(get_db),
):
    try:
        return get_view(db, _uuid(interpretation_id, "interpretation"), parse_as_of(as_of))
    except (Invalid, NotFound) as err:
        raise _http_error(db, err)


@router.post("/{interpretation_id}/evidence/{evidence_id}/review", response_model=dict)
async def review(
    interpretation_id: str,
    evidence_id: str,
    payload: ReviewInput,
    db: Session = Depends(get_db),
):
    try:
        return review_evidence(
            db,
            _uuid(interpretation_id, "interpretation"),
            _uuid(evidence_id, "evidence"),
            payload.verdict,
            payload.revision_id,
        )
    except (Invalid, NotFound, Conflict) as err:
        raise _http_error(db, err)
