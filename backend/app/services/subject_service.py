"""Subjects: the named individuals of a class in a project that tracks them.

On disk a subject is one folder, ``{dest}/{class}/{subject}/``, with a folder per
format inside and files named ``{subject}-0001.{ext}``.
"""

from pathlib import Path

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models import Project, ProjectClass, ProjectSubject
from app.repositories.capture_repository import CaptureRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.subject_repository import SubjectRepository
from app.schemas.project import SubjectOut
from app.services.event_hub import EventHub
from app.services.file_moves import move_all, prune_empty
from app.services.image_writer import FORMATS, shot_dir
from app.utils.naming import image_name, parse_index
from app.utils.time import utcnow


class SubjectService:
    def __init__(self, db: Session, hub: EventHub) -> None:
        self.db = db
        self.hub = hub
        self.projects = ProjectRepository(db)
        self.subjects = SubjectRepository(db)
        self.captures = CaptureRepository(db)

    def list(self, project_id: int, class_id: int) -> list[SubjectOut]:
        _, cls = self._class(project_id, class_id)
        counts = self.subjects.capture_counts(cls.id)
        return [self._out(s, counts.get(s.id, 0)) for s in self.subjects.list_for_class(cls.id)]

    def create(self, project_id: int, class_id: int, name: str) -> SubjectOut:
        """Name the subject to photograph next. An existing name is selected, not duplicated."""
        project, cls = self._class(project_id, class_id)
        subject = self.subjects.get_by_name(cls.id, name)
        if subject is None:
            subject = self.subjects.add(ProjectSubject(project_id=project.id, class_id=cls.id, name=name))
        subject.last_used_at = utcnow()
        self.db.commit()
        self._ensure_dirs(project, cls, subject)
        self._changed(project.id, cls.id)
        return self._out(subject, self.subjects.capture_counts(cls.id).get(subject.id, 0))

    def rename(self, project_id: int, class_id: int, subject_id: int, new_name: str) -> SubjectOut:
        project, cls = self._class(project_id, class_id)
        subject = self._require(cls, subject_id)
        if subject.name == new_name:
            return self._out(subject, len(self.captures.for_subject(subject.id)))
        other = self.subjects.get_by_name(cls.id, new_name)
        if other is not None and other.id != subject.id:
            raise ConflictError(f'"{new_name}" already exists in {cls.name}')

        old = subject.name
        records = self.captures.for_subject(subject.id)
        moves: list[tuple[Path, Path]] = []
        updates = []
        for record in records:
            files = {}
            for key, raw in record.files.items():
                src = Path(raw)
                # .../{class}/{old}/{format}/{old}-0001.ext -> .../{class}/{new}/{format}/{new}-0001.ext
                dst = src.parents[2] / new_name / src.parent.name / f"{image_name(new_name, record.index)}{src.suffix}"
                if src.exists():
                    moves.append((src, dst))
                files[key] = str(dst)
            updates.append((record, image_name(new_name, record.index), files))

        # Files in the subject's folder that the database does not track.
        old_dir = Path(project.destination_dir) / cls.name / old
        tracked = {src for src, _ in moves}
        if old_dir.is_dir():
            for entry in old_dir.rglob("*"):
                idx = parse_index(entry.stem, old) if entry.is_file() else None
                if idx is not None and entry not in tracked:
                    target_dir = old_dir.parent / new_name / entry.parent.relative_to(old_dir)
                    moves.append((entry, target_dir / f"{image_name(new_name, idx)}{entry.suffix}"))

        move_all(moves)
        for record, name, files in updates:
            record.image_name, record.files, record.subject_name = name, files, new_name
        subject.name = new_name
        self.db.commit()
        prune_empty({src.parent for src, _ in moves} | {old_dir}, Path(project.destination_dir))
        self._ensure_dirs(project, cls, subject)
        self._changed(project.id, cls.id)
        return self._out(subject, len(records))

    def delete(self, project_id: int, class_id: int, subject_id: int) -> None:
        project, cls = self._class(project_id, class_id)
        subject = self._require(cls, subject_id)
        taken = len(self.captures.for_subject(subject.id))
        if taken:
            raise ConflictError(f"{subject.name} already has {taken} images; only an empty subject can be deleted")
        subject_dir = Path(project.destination_dir) / cls.name / subject.name
        self.subjects.delete(subject)
        self.db.commit()
        prune_empty({shot_dir(project.destination_dir, f, cls.name, subject.name) for f in FORMATS.values()}
                    | {subject_dir}, Path(project.destination_dir) / cls.name)
        self._changed(project.id, cls.id)

    # -- helpers -----------------------------------------------------------

    def _class(self, project_id: int, class_id: int) -> tuple[Project, ProjectClass]:
        project = self.projects.get(project_id)
        if project is None:
            raise NotFoundError("Project not found")
        if not project.subject_mode:
            raise AppError("This project does not track subjects")
        cls = next((c for c in project.classes if c.id == class_id), None)
        if cls is None:
            raise NotFoundError("Class not found in this project")
        return project, cls

    def _require(self, cls: ProjectClass, subject_id: int) -> ProjectSubject:
        subject = self.subjects.get(subject_id)
        if subject is None or subject.class_id != cls.id:
            raise NotFoundError("Subject not found in this class")
        return subject

    @staticmethod
    def _ensure_dirs(project: Project, cls: ProjectClass, subject: ProjectSubject) -> None:
        for key in project.formats:
            folder = shot_dir(project.destination_dir, FORMATS[key], cls.name, subject.name)
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass  # writing the first shot reports the real error

    @staticmethod
    def _out(subject: ProjectSubject, count: int) -> SubjectOut:
        return SubjectOut(
            id=subject.id, class_id=subject.class_id, name=subject.name, count=count,
            created_at=subject.created_at, last_used_at=subject.last_used_at,
        )

    def _changed(self, project_id: int, class_id: int) -> None:
        self.hub.publish_threadsafe("subjects.updated", {"project_id": project_id, "class_id": class_id})
        self.hub.publish_threadsafe("project.updated", {"id": project_id})
