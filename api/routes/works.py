"""HTTP boundary for immutable Work compositions."""

from uuid import UUID

from apps.work_composition import (
    InvalidWork,
    WorkConflict,
    create_work,
    current_work_references,
    get_work,
    list_works,
    replace_work,
    soft_delete_work,
)
from fastapi import APIRouter, Depends, HTTPException, Query
from models import get_db
from schemas import WorkDocumentInput, WorkReplaceInput
from sqlalchemy.orm import Session


router = APIRouter(prefix="/api/works")


def _uuid(value: str, resource: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {resource} ID format")


@router.post("", response_model=dict, status_code=201)
async def create(payload: WorkDocumentInput, db: Session = Depends(get_db)):
    try:
        return create_work(db, payload)
    except InvalidWork as err:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(err))


@router.get("", response_model=list[dict])
async def list_current(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    return list_works(db, limit, offset)


@router.get("/references/note/{note_id}", response_model=list[dict])
async def references_for_note(note_id: str, db: Session = Depends(get_db)):
    return current_work_references(db, _uuid(note_id, "note"))


@router.get("/{work_id}", response_model=dict)
async def get_current(work_id: str, db: Session = Depends(get_db)):
    work = get_work(db, _uuid(work_id, "work"))
    if work is None:
        raise HTTPException(status_code=404, detail="Work not found")
    return work


@router.put("/{work_id}", response_model=dict)
async def replace(
    work_id: str,
    payload: WorkReplaceInput,
    db: Session = Depends(get_db),
):
    try:
        result = replace_work(
            db,
            _uuid(work_id, "work"),
            payload.base_revision_id,
            payload,
        )
    except InvalidWork as err:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(err))
    except WorkConflict as err:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "detail": str(err),
                "current_revision_id": str(err.current_revision_id),
            },
        )
    if result is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Work not found")
    return result


@router.delete("/{work_id}", response_model=dict)
async def delete(work_id: str, db: Session = Depends(get_db)):
    parsed_id = _uuid(work_id, "work")
    if not soft_delete_work(db, parsed_id):
        raise HTTPException(status_code=404, detail="Work not found")
    return {"success": True, "work_id": work_id}
