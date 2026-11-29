from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.time import utcnow


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    destination_dir: Mapped[str] = mapped_column(String(1024))
    # Output format keys, see app.services.image_writer.FORMATS
    formats: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Subjects: every shot also belongs to one named individual (a child, a cat,
    # one product), and the folders become {dest}/{class}/{subject}/{format}/.
    subject_mode: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    classes: Mapped[list["ProjectClass"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectClass.position",
    )


class ProjectClass(Base):
    __tablename__ = "project_classes"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="classes")
    subjects: Mapped[list["ProjectSubject"]] = relationship(
        back_populates="project_class", cascade="all, delete-orphan"
    )


class ProjectSubject(Base):
    """One individual photographed under a class, e.g. the child "Dani" in "stunting"."""

    __tablename__ = "project_subjects"
    __table_args__ = (UniqueConstraint("class_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("project_classes.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Selected or photographed most recently; switching back to a class resumes this subject.
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project_class: Mapped[ProjectClass] = relationship(back_populates="subjects")
