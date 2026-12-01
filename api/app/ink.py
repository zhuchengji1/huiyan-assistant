"""Versioned private handwriting layers for fixed-layout reading pages."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, Integer, JSON, String, update as sql_update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapped, mapped_column
from fastapi import HTTPException

from .database import Base

Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Stroke(BaseModel):
    id: UUID
    tool: Literal['pen', 'marker']
    color: Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]
    width: Annotated[float, Field(ge=.001, le=.06, allow_inf_nan=False)]
    points: Annotated[list[tuple[Unit, Unit, Unit]], Field(min_length=1, max_length=2048)]


class InkUpdate(BaseModel):
    revision: Annotated[int, Field(ge=0, le=2**31-2)]
    strokes: Annotated[list[Stroke], Field(max_length=500)]


class InkPage(Base):
    __tablename__ = 'reader_ink_pages'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    page: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    strokes: Mapped[list] = mapped_column(JSON)


def load_page(db, doc, page):
    row = db.get(InkPage, (doc.id, doc.version, page))
    if not row or row.user_id != doc.user_id:
        return {'revision': 0, 'strokes': []}
    return {'revision': row.revision, 'strokes': row.strokes}


def save_page(db, doc, page, update):
    if sum(len(stroke.points) for stroke in update.strokes) > 60000:
        raise HTTPException(422, '本页笔迹已达到容量上限')
    if len({stroke.id for stroke in update.strokes}) != len(update.strokes):
        raise HTTPException(422, '笔迹编号重复')
    strokes = [stroke.model_dump(mode='json') for stroke in update.strokes]
    revision = update.revision + 1
    statement = insert(InkPage).values(document_id=doc.id, version=doc.version, page=page,
                                       user_id=doc.user_id, revision=revision, strokes=strokes)
    if update.revision == 0:
        statement = statement.on_conflict_do_nothing()
    else:
        statement = (sql_update(InkPage)
                     .where(InkPage.document_id == doc.id, InkPage.version == doc.version,
                            InkPage.page == page, InkPage.user_id == doc.user_id, InkPage.revision == update.revision)
                     .values(revision=revision, strokes=strokes))
    result = db.execute(statement)
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, '此页笔迹已在另一设备更新')
    db.commit()
    return {'revision': revision, 'strokes': strokes}
