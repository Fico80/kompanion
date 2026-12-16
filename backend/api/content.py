"""User content: dashboard tiles and note files."""
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException, Request

from capabilities.notes import executor as notes_exec
from shared import tiles as tiles_store

router = APIRouter(prefix="/api", tags=["content"])


@router.get("/tiles")
def tiles_get():
    return tiles_store.load_tiles()


@router.put("/tiles")
async def tiles_put(request: Request):
    try:
        return tiles_store.save_tiles(await request.json())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/notes")
def notes_list(q: str | None = None):
    return notes_exec.list_note_files(q)


class NoteRequest(BaseModel):
    content: str = Field(min_length=1, max_length=200000)
    category: str = Field(default="", max_length=60)
    important: bool = False
    archived: bool = False
    revision: str | None = None


class OrganizationRequest(BaseModel):
    content: str = Field(min_length=1, max_length=200000)


def _note_change(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except FileNotFoundError:
        raise HTTPException(404, "Notiz nicht gefunden.")
    except FileExistsError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/notes")
def notes_create(req: NoteRequest):
    return _note_change(notes_exec.write_note_file, **req.model_dump())


@router.post("/notes/organize")
def notes_organize(req: OrganizationRequest):
    return notes_exec.suggest_note_organization(req.content)


@router.put("/notes/{name}")
def notes_update(name: str, req: NoteRequest):
    return _note_change(notes_exec.write_note_file, name=name, **req.model_dump())


@router.delete("/notes/{name}")
def notes_delete(name: str, revision: str):
    _note_change(notes_exec.delete_note_file, name, revision)
    return {"ok": True}


@router.get("/notes/{name}")
def notes_read(name: str):
    note = notes_exec.read_note_file(name)
    if note is None:
        raise HTTPException(404, "note not found")
    return note
