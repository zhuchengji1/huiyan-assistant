"""Private memos and positioned objects for reading views."""
from typing import Annotated, Literal
import re
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import ForeignKey, Integer, JSON, String, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .reading import kind, word_blocks

Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Block = Annotated[str, Field(pattern=r'^b[0-9]+$', max_length=25)]


class Memo(BaseModel):
    type: Literal['memo']
    text: Annotated[str, Field(max_length=6000)]


class Positioned(BaseModel):
    box: tuple[Unit, Unit, Unit, Unit]
    block: Block | None = None

    @model_validator(mode='after')
    def validate_box(self):
        x, y, width, height = self.box
        if width < .01 or height < .01 or x + width > 1.000001 or y + height > 1.000001:
            raise ValueError('标注位置超出阅读区域')
        return self


class Frame(Positioned):
    type: Literal['frame']
    color: Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]
    width: Literal[2, 4, 6, 8]


class TextBox(Positioned):
    type: Literal['text']
    text: Annotated[str, Field(max_length=1800)]
    font_size: Annotated[int, Field(ge=12, le=48)] = 18
    color: Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')] = '#172949'
    bold: bool = False
    finished: bool = True


class Edit(BaseModel):
    value: Annotated[Memo | Frame | TextBox, Field(discriminator='type')] | None


class ReaderAnnotation(Base):
    __tablename__ = 'reader_annotations'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(45), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


def validate_scope(doc, scope, page_count):
    if scope == 'article' and kind(doc) == 'article':
        return
    if re.fullmatch(r'p[1-9][0-9]{0,8}', scope) and int(scope[1:]) <= page_count:
        return
    raise HTTPException(422, '备注范围无效')


def load_annotations(db, doc, scope):
    statement = select(ReaderAnnotation).where(ReaderAnnotation.document_id == doc.id,
                                               ReaderAnnotation.version == doc.version, ReaderAnnotation.scope == scope)
    return {item.key: item.value for item in db.scalars(statement)}


def save_annotation(db, doc, scope, key, value):
    if key == 'memo' and scope != 'article':
        is_memo = True
    elif scope == 'article' and key.startswith('memo-'):
        block_id = key.removeprefix('memo-')
        if not any(part['id'] == block_id for part in word_blocks(doc)):
            raise HTTPException(422, '章节位置无效')
        is_memo = True
    else:
        try:
            if str(UUID(key)) != key:
                raise ValueError
        except ValueError:
            raise HTTPException(422, '标注编号无效') from None
        is_memo = False

    if value is not None and is_memo != isinstance(value, Memo):
        raise HTTPException(422, '标注类型与位置不匹配')
    if isinstance(value, Positioned):
        if scope == 'article':
            if not any(part['id'] == value.block for part in word_blocks(doc)):
                raise HTTPException(422, '段落位置无效')
        elif value.block is not None:
            raise HTTPException(422, '页内标注不需要段落位置')

    identity = (doc.id, doc.version, scope, key)
    if value is None or isinstance(value, Memo) and not value.text:
        row = db.get(ReaderAnnotation, identity)
        if row:
            db.delete(row)
    else:
        statement = insert(ReaderAnnotation).values(document_id=doc.id, version=doc.version, scope=scope,
                                                     key=key, value=value.model_dump(mode='json'))
        db.execute(statement.on_conflict_do_update(set_={'value': statement.excluded.value}))
    db.commit()
    return {'saved': True}
