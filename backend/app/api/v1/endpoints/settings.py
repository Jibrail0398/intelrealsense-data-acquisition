from fastapi import APIRouter

from app.api.deps import Hub, SessionSvc, SettingsSvc
from app.schemas.settings import CaptureRules, SessionState

router = APIRouter(tags=["settings"])


@router.get("/settings/capture-rules", response_model=CaptureRules)
def get_capture_rules(settings: SettingsSvc) -> CaptureRules:
    return settings.capture_rules()


@router.put("/settings/capture-rules", response_model=CaptureRules)
def save_capture_rules(rules: CaptureRules, settings: SettingsSvc, hub: Hub) -> CaptureRules:
    saved = settings.save_capture_rules(rules)
    hub.publish_threadsafe("settings.capture_rules", saved)
    return saved


@router.get("/session", response_model=SessionState)
def get_session(session: SessionSvc) -> SessionState:
    return session.get()


@router.put("/session", response_model=SessionState)
def save_session(state: SessionState, session: SessionSvc) -> SessionState:
    """The project, class and subject the capture screen points at; decides where shots are saved.
    A subject from another class is replaced by the subject last used in the chosen class."""
    return session.save(state)
