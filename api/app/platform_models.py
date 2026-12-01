from sqlalchemy import String, Text, Integer, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base
from .models import uuid

class SessionToken(Base):
    __tablename__ = 'session_tokens'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    role: Mapped[str] = mapped_column(String(16))
    expires: Mapped[int] = mapped_column(Integer)

class AssistantRecordState(Base):
    __tablename__ = 'assistant_record_states'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    record_key: Mapped[str] = mapped_column(String(120), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated: Mapped[int] = mapped_column(Integer)


class Conversation(Base):
    __tablename__ = 'conversations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20), default='general')
    title: Mapped[str] = mapped_column(String(120), default='新对话')
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default='exchange')
    scope: Mapped[list] = mapped_column(JSON, default=list)
    style: Mapped[str] = mapped_column(String(20), default='auto')
    updated: Mapped[int] = mapped_column(Integer, default=0)

class Message(Base):
    __tablename__ = 'messages'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey('conversations.id'), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='complete')
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[int] = mapped_column(Integer)

class RequestRecord(Base):
    __tablename__ = 'request_records'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    question: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    trace: Mapped[dict] = mapped_column(JSON, default=dict)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created: Mapped[int] = mapped_column(Integer)

class Task(Base):
    __tablename__ = 'tasks'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    category: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default='queued')
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[int] = mapped_column(Integer)

class Activity(Base):
    __tablename__ = 'activity_events'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)

class SavedItem(Base):
    __tablename__ = 'saved_items'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(200), default='学习笔记')
    content: Mapped[str] = mapped_column(Text, default='')
    note: Mapped[str] = mapped_column(Text, default='')
    updated: Mapped[int] = mapped_column(Integer)

class Feedback(Base):
    __tablename__ = 'answer_feedback'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36))
    message_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='open')

class Exercise(Base):
    __tablename__ = 'exercises'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    request_key: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    draft: Mapped[dict] = mapped_column(JSON, default=dict)
    hints: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint('user_id', 'request_key'),)

class PracticePin(Base):
    __tablename__ = 'practice_pins'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'),primary_key=True)
    kind: Mapped[str] = mapped_column(String(12),primary_key=True)
    item_id: Mapped[str] = mapped_column(String(75),primary_key=True)
    created: Mapped[int] = mapped_column(Integer)


class ReviewFavorite(Base):
    __tablename__ = 'review_favorites'
    submission_id: Mapped[str] = mapped_column(ForeignKey('submissions.id'),primary_key=True)
    question_id: Mapped[str] = mapped_column(String(64),primary_key=True)


class Submission(Base):
    __tablename__ = 'submissions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    exercise_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str] = mapped_column(String(36))
    request_key: Mapped[str] = mapped_column(String(64))
    answers: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default='grading')
    created: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint('exercise_id', 'request_key'),)

class QuestionTutoringTurn(Base):
    __tablename__ = 'question_tutoring_turns'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey('submissions.id'), index=True)
    question_id: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)
    created: Mapped[int] = mapped_column(Integer)


class TutoringTurn(Base):
    __tablename__ = 'tutoring_turns'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uuid)
    submission_id: Mapped[str] = mapped_column(String(36),index=True)
    user_id: Mapped[str] = mapped_column(String(36),index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    created: Mapped[int] = mapped_column(Integer)
