from fastapi import APIRouter, status

from app.api.deps import Subjects
from app.schemas.project import SubjectCreate, SubjectOut, SubjectUpdate

router = APIRouter(prefix="/projects/{project_id}/classes/{class_id}/subjects", tags=["subjects"])


@router.get("", response_model=list[SubjectOut])
def list_subjects(project_id: int, class_id: int, service: Subjects) -> list[SubjectOut]:
    """Subjects of one class, most recently used first."""
    return service.list(project_id, class_id)


@router.post("", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(project_id: int, class_id: int, data: SubjectCreate, service: Subjects) -> SubjectOut:
    """Name the next subject; an existing name in this class is returned instead of duplicated."""
    return service.create(project_id, class_id, data.name)


@router.patch("/{subject_id}", response_model=SubjectOut)
def rename_subject(
    project_id: int, class_id: int, subject_id: int, data: SubjectUpdate, service: Subjects
) -> SubjectOut:
    """Rename the subject, its folder and every file named after it."""
    return service.rename(project_id, class_id, subject_id, data.name)


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(project_id: int, class_id: int, subject_id: int, service: Subjects) -> None:
    """Only a subject without images can be deleted."""
    service.delete(project_id, class_id, subject_id)
