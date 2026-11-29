"""Projects that track subjects: {dest}/{class}/{subject}/{format}/{subject}-0001.ext"""

import time
from pathlib import Path

API = "/api/v1"


def _project(client, dest: Path, classes=("stunting", "tidak stunting"), formats=("png", "npy")) -> dict:
    res = client.post(f"{API}/projects", json={
        "name": f"Subjects {time.monotonic_ns()}", "destination_dir": str(dest),
        "formats": list(formats), "classes": list(classes), "subject_mode": True,
    })
    assert res.status_code == 201, res.text
    return res.json()


def _subject(client, project, cls, name) -> dict:
    res = client.post(f"{API}/projects/{project['id']}/classes/{cls['id']}/subjects", json={"name": name})
    assert res.status_code == 201, res.text
    return res.json()


def _shoot(client, project, cls, subject, n=1):
    res = client.post(f"{API}/capture", json={
        "project_id": project["id"], "class_id": cls["id"], "subject_id": subject["id"] if subject else None,
        "images_per_take": n, "burst_interval_ms": 0,
    })
    return res


def test_layout_and_numbering_per_subject(client, tmp_path):
    dest = tmp_path / "ds"
    project = _project(client, dest)
    assert project["subject_mode"] is True
    stunting = project["classes"][0]
    assert (dest / "stunting").is_dir() and not (dest / "png").exists()

    dani = _subject(client, project, stunting, "Dani")
    assert (dest / "stunting" / "Dani" / "png").is_dir() and (dest / "stunting" / "Dani" / "npy").is_dir()
    assert _subject(client, project, stunting, "  dani ")["id"] == dani["id"]  # selected, not duplicated

    nxt = client.get(f"{API}/capture/next-name", params={
        "project_id": project["id"], "class_id": stunting["id"], "subject_id": dani["id"]}).json()
    assert nxt["image_name"] == "Dani-0001"
    assert nxt["paths"]["png"] == str(dest / "stunting" / "Dani" / "png" / "Dani-0001.png")

    shots = _shoot(client, project, stunting, dani, n=3).json()["captures"]
    assert [s["image_name"] for s in shots] == ["Dani-0001", "Dani-0002", "Dani-0003"]
    assert all(s["subject_name"] == "Dani" for s in shots)
    assert (dest / "stunting" / "Dani" / "npy" / "Dani-0003.npy").is_file()

    aldi = _subject(client, project, stunting, "Aldi")
    assert _shoot(client, project, stunting, aldi).json()["captures"][0]["image_name"] == "Aldi-0001"

    listed = client.get(f"{API}/projects/{project['id']}/classes/{stunting['id']}/subjects").json()
    assert [(s["name"], s["count"]) for s in listed] == [("Aldi", 1), ("Dani", 3)]  # most recent first
    body = client.get(f"{API}/projects/{project['id']}").json()
    assert body["classes"][0]["subject_count"] == 2 and body["classes"][0]["count"] == 4

    found = client.get(f"{API}/history", params={"project_id": project["id"], "q": "dani"}).json()
    assert found["total"] == 3


def test_capture_requires_a_subject(client, tmp_path):
    project = _project(client, tmp_path / "ds")
    res = _shoot(client, project, project["classes"][0], None)
    assert res.status_code == 400 and res.json()["error"]["code"] == "subject_required"

    other = _project(client, tmp_path / "ds2")
    elsewhere = _subject(client, other, other["classes"][1], "Budi")
    res = _shoot(client, project, project["classes"][0], elsewhere)
    assert res.status_code == 404


def test_subject_stays_with_its_class(client, tmp_path):
    project = _project(client, tmp_path / "ds")
    stunting, normal = project["classes"]
    dani = _subject(client, project, stunting, "Dani")
    put = lambda **kw: client.put(f"{API}/session", json={"active_project_id": project["id"], **kw}).json()  # noqa: E731

    assert put(active_class_id=stunting["id"], active_subject_id=dani["id"])["active_subject_id"] == dani["id"]
    # Arrow key to the next class: Dani does not follow; that class has no subject yet.
    assert put(active_class_id=normal["id"], active_subject_id=dani["id"])["active_subject_id"] is None
    siti = _subject(client, project, normal, "Siti")
    assert put(active_class_id=normal["id"], active_subject_id=siti["id"])["active_subject_id"] == siti["id"]
    # Back to the first class: its last subject is resumed.
    assert put(active_class_id=stunting["id"], active_subject_id=siti["id"])["active_subject_id"] == dani["id"]


def test_rename_subject_and_class_move_files(client, tmp_path):
    dest = tmp_path / "ds"
    project = _project(client, dest)
    stunting = project["classes"][0]
    dani = _subject(client, project, stunting, "Dani")
    _shoot(client, project, stunting, dani, n=2)
    _subject(client, project, stunting, "Empty")  # a subject without shots must survive the class rename

    res = client.patch(f"{API}/projects/{project['id']}/classes/{stunting['id']}/subjects/{dani['id']}",
                       json={"name": "Daniel"})
    assert res.status_code == 200, res.text
    assert (dest / "stunting" / "Daniel" / "png" / "Daniel-0002.png").is_file()
    assert not (dest / "stunting" / "Dani").exists()

    res = client.patch(f"{API}/projects/{project['id']}/classes/{stunting['id']}", json={"name": "severe"})
    assert res.status_code == 200, res.text
    assert (dest / "severe" / "Daniel" / "npy" / "Daniel-0001.npy").is_file()
    assert (dest / "severe" / "Empty" / "png").is_dir()
    assert not (dest / "stunting").exists()

    items = client.get(f"{API}/history", params={"project_id": project["id"]}).json()["items"]
    assert {i["subject_name"] for i in items} == {"Daniel"} and {i["class_name"] for i in items} == {"severe"}
    assert all(Path(p).is_file() for i in items for p in i["files"].values())
    nxt = client.get(f"{API}/capture/next-name", params={
        "project_id": project["id"], "class_id": stunting["id"], "subject_id": dani["id"]}).json()
    assert nxt["image_name"] == "Daniel-0003"


def test_delete_subject_only_when_empty(client, tmp_path):
    dest = tmp_path / "ds"
    project = _project(client, dest)
    cls = project["classes"][0]
    base = f"{API}/projects/{project['id']}/classes/{cls['id']}/subjects"
    dani = _subject(client, project, cls, "Dani")
    _shoot(client, project, cls, dani)
    typo = _subject(client, project, cls, "Dnai")

    assert client.delete(f"{base}/{dani['id']}").status_code == 409
    assert client.delete(f"{base}/{typo['id']}").status_code == 204
    assert not (dest / "stunting" / "Dnai").exists()
    assert (dest / "stunting" / "Dani" / "png" / "Dani-0001.png").is_file()


def test_subject_mode_locked_after_first_shot(client, tmp_path):
    project = _project(client, tmp_path / "ds")
    assert client.patch(f"{API}/projects/{project['id']}", json={"subject_mode": False}).json()["subject_mode"] is False
    client.patch(f"{API}/projects/{project['id']}", json={"subject_mode": True})
    cls = project["classes"][0]
    _shoot(client, project, cls, _subject(client, project, cls, "Dani"))
    assert client.patch(f"{API}/projects/{project['id']}", json={"subject_mode": False}).status_code == 409


def test_delete_subject_project_with_files(client, tmp_path):
    root = tmp_path / "parent"
    dest = root / "ds"
    project = _project(client, dest)
    cls = project["classes"][0]
    _shoot(client, project, cls, _subject(client, project, cls, "Dani"), n=2)
    (dest / "notes.txt").write_text("the user's own file")

    res = client.delete(f"{API}/projects/{project['id']}", params={"delete_files": True}).json()
    assert res["deleted_files"] == 4 and res["errors"] == []
    assert not (dest / "stunting").exists() and not (dest / "tidak stunting").exists()
    assert (dest / "notes.txt").is_file()
    assert root.is_dir()  # nothing above the destination is ever removed
