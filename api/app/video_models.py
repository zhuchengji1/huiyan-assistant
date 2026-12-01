from sqlalchemy import String, Integer, JSON, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base
from .models import uuid


class VideoSource(Base):
    __tablename__ = 'video_sources'
    __table_args__ = (UniqueConstraint('user_id', 'mid'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    mid: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(120))
    exam_year: Mapped[int] = mapped_column(Integer, default=2027)
    enabled: Mapped[int] = mapped_column(Integer, default=1)
    checked: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default='')


class VideoEntry(Base):
    __tablename__ = 'video_entries'
    __table_args__ = (UniqueConstraint('user_id', 'bvid'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    source_id: Mapped[str] = mapped_column(String(36), index=True)
    bvid: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(500))
    published: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(24), default='queued')
    stage: Mapped[str] = mapped_column(String(120), default='等待处理')
    updated: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
