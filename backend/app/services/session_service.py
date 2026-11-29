"""The project, class and subject the Capture screen points at; together they decide where shots go."""

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.repositories.project_repository import ProjectRepository
from app.repositories.subject_repository import SubjectRepository
from app.schemas.settings import SessionState
from app.services.settings_service import SettingsService
from app.utils.time import utcnow


class SessionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.projects = ProjectRepository(db)
        self.subjects = SubjectRepository(db)
        self.settings = SettingsService(db)

    def get(self) -> SessionState:
        return self.settings.session()

    def save(self, state: SessionState) -> SessionState:
        if state.active_project_id is None:
            return self.settings.save_session(SessionState())

        project = self.projects.get(state.active_project_id)
        if project is None:
            raise NotFoundError("Project not found")
        if state.active_class_id is not None and all(c.id != state.active_class_id for c in project.classes):
            raise NotFoundError("Class not found in this project")
        if state.active_class_id is None and project.classes:
            state.active_class_id = min(project.classes, key=lambda c: c.position).id

        state.active_subject_id = self._subject_for(project.subject_mode, state)
        return self.settings.save_session(state)

    def _subject_for(self, subject_mode: bool, state: SessionState) -> int | None:
        if not subject_mode or state.active_class_id is None:
            return None
        subject = self.subjects.get(state.active_subject_id) if state.active_subject_id else None
        if subject is None or subject.class_id != state.active_class_id:
            # Switched class (or none chosen): resume the subject last used in that class,
            # so a subject never follows the arrow keys into another class.
            subject = self.subjects.most_recent(state.active_class_id)
        if subject is None:
            return None
        subject.last_used_at = utcnow()
        self.db.commit()
        return subject.id
