from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CaptureRecord, ProjectSubject


class SubjectRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_class(self, class_id: int) -> list[ProjectSubject]:
        stmt = (
            select(ProjectSubject)
            .where(ProjectSubject.class_id == class_id)
            .order_by(ProjectSubject.last_used_at.desc(), ProjectSubject.id.desc())
        )
        return list(self.db.scalars(stmt))

    def get(self, subject_id: int) -> ProjectSubject | None:
        return self.db.get(ProjectSubject, subject_id)

    def get_by_name(self, class_id: int, name: str) -> ProjectSubject | None:
        stmt = select(ProjectSubject).where(
            ProjectSubject.class_id == class_id, func.lower(ProjectSubject.name) == name.lower()
        )
        return self.db.scalar(stmt)

    def most_recent(self, class_id: int) -> ProjectSubject | None:
        stmt = (
            select(ProjectSubject)
            .where(ProjectSubject.class_id == class_id)
            .order_by(ProjectSubject.last_used_at.desc(), ProjectSubject.id.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def add(self, subject: ProjectSubject) -> ProjectSubject:
        self.db.add(subject)
        self.db.flush()
        return subject

    def delete(self, subject: ProjectSubject) -> None:
        self.db.delete(subject)

    def capture_counts(self, class_id: int) -> dict[int, int]:
        stmt = (
            select(CaptureRecord.subject_id, func.count())
            .join(ProjectSubject, ProjectSubject.id == CaptureRecord.subject_id)
            .where(ProjectSubject.class_id == class_id)
            .group_by(CaptureRecord.subject_id)
        )
        return {sid: n for sid, n in self.db.execute(stmt)}

    def counts_per_class(self, project_id: int) -> dict[int, int]:
        stmt = (
            select(ProjectSubject.class_id, func.count())
            .where(ProjectSubject.project_id == project_id)
            .group_by(ProjectSubject.class_id)
        )
        return {cid: n for cid, n in self.db.execute(stmt)}
