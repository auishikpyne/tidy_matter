"""Legal research: search the official law and the firm's own documents.

Its own section, not part of any case (docs/legal-research.md). Firm staff only.
Version 1 is search only: everything returned is stored text with its stored citation.
No AI writes anything here: an AI only chooses which stored passages answer the search (research/choose.py).

Firm documents: admins and attorneys add and remove them; all of the firm's staff search them.
They are saved as the signed-in user, so the database rules decide (and the audit log names who).
"""
import hashlib
import threading
import uuid
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from file_safety import MAX_UPLOAD_BYTES, RESEARCH_EXTENSIONS, check_extension, safe_filename
from verdikt.legal.fetch import sha256
from verdikt.research import firm_docs
from verdikt.supabase_admin import SupabaseError, delete_file, signed_url, upload_file

from verdikt.auth import CurrentUser, current_user
from verdikt.cases import staff_membership
from verdikt.db import user_tx
from verdikt.research import embed
from verdikt.research.load import PASSAGE_COLS
from verdikt.research import search as research

router = APIRouter(prefix="/api/v2/research", tags=["research"])

# Load the meaning model in the background when the server starts, so the first search is not slow.
threading.Thread(target=embed._model, daemon=True, name="research-model").start()


@router.get("/search")
def search(q: str = Query(min_length=2, max_length=300), user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        found = research.search_checked(conn, q)
        if not found["results"]:
            # "No source found": say what was searched, never guess.
            found["library"] = research.library(conn)
        return found


@router.get("/passages/{passage_id}")
def passage(passage_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        found = research.passage(conn, passage_id)
        if not found:
            raise HTTPException(status_code=404, detail="This passage is not in the library.")
        return found


@router.get("/library")
def library(user: CurrentUser = Depends(current_user)) -> list[dict]:
    with user_tx(user) as conn:
        staff_membership(conn)
        return research.library(conn)


# ---------- Firm documents ----------

MIME = {".pdf": "application/pdf", ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
MANAGERS = ("admin", "attorney")
BUCKET = "research-documents"      # private; apart from clients' case documents


def _documents(conn, member: dict) -> dict:
    rows = conn.execute(
        """
        select s.id, s.title, s.file_name, s.size_bytes, s.copied_on as added_on, m.full_name as added_by,
               (select count(*) from verdikt.research_passages p where p.source_id = s.id) as passages
        from verdikt.research_sources s
        left join verdikt.firm_members m on m.firm_id = s.firm_id and m.user_id = s.uploaded_by
        where s.firm_id = %s order by s.created_at desc
        """, (member["firm_id"],)).fetchall()
    return {"documents": rows, "can_manage": member["role"] in MANAGERS}


@router.get("/documents")
def documents(user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        return _documents(conn, staff_membership(conn))


@router.post("/documents")
def add_document(file: UploadFile = File(...), title: str = Form(default="", max_length=200),
                 user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
    if member["role"] not in MANAGERS:
        raise HTTPException(status_code=403, detail="Only an admin or attorney can add firm documents.")

    # 1. Check the file, and read its words (before storing anything)
    name = safe_filename(file.filename)
    ext = check_extension(name, RESEARCH_EXTENSIONS)
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 25 MB.")
    if not content:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if not firm_docs.looks_like(ext, content[:16]):
        raise HTTPException(status_code=415, detail="This file's contents do not match its type.")
    title = " ".join(title.split()) or name.rsplit(".", 1)[0].replace("_", " ")
    try:
        reading = firm_docs.read(ext, content, name, title)
    except firm_docs.Unreadable as e:
        raise HTTPException(status_code=422, detail=str(e))
    digest = hashlib.sha256(content).hexdigest()
    vecs = embed.vectors([embed.passage_text(p) for p in reading.passages])

    # 2. Store the original, then record it and its passages in one step. If recording fails,
    #    remove the stored file, so nothing is left half-added.
    source_id = f"firm-{uuid.uuid4()}"
    path = f"{member['firm_id']}/research/{source_id}/{name}"
    try:
        upload_file(path, content, MIME[ext], BUCKET)
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=f"{e} Please try again.")
    try:
        with user_tx(user) as conn:
            conn.execute(
                "insert into verdikt.research_sources (id, firm_id, title, version, download_sha256, copied_on,"
                " file_name, uploaded_by, storage_path, mime_type, size_bytes)"
                " values (%s, %s, %s, 'As uploaded', %s, %s, %s, auth.uid(), %s, %s, %s)",
                (source_id, member["firm_id"], title, digest, date.today(), name, path, MIME[ext], len(content)))
            with conn.cursor() as cur:
                cur.executemany(
                    f"insert into verdikt.research_passages ({', '.join(PASSAGE_COLS)}, page)"
                    f" values ({', '.join(['%s'] * (len(PASSAGE_COLS) + 1))})",
                    [(source_id, n, p["citation"], None, p["section"], p["section_heading"], p["heading"], None,
                      p["text"], p["text"], "[]", None, sha256(p["text"]), embed.as_sql(v), p["page"])
                     for n, (p, v) in enumerate(zip(reading.passages, vecs))])
            result = _documents(conn, member)
    except psycopg.errors.UniqueViolation:
        delete_file(path, BUCKET)
        raise HTTPException(status_code=409, detail="This file is already in your firm's documents.")
    except Exception:
        delete_file(path, BUCKET)
        raise
    result["added"] = {"id": source_id, "passages": len(reading.passages),
                       "pages_without_text": reading.pages_without_text}
    return result


@router.get("/documents/{source_id}/link")
def document_link(source_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """A link to open the original file that stops working after 2 minutes. The firm's staff only."""
    with user_tx(user) as conn:
        staff_membership(conn)
        row = conn.execute("select storage_path from verdikt.research_sources where id = %s and firm_id is not null",
                           (source_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        return {"url": signed_url(row["storage_path"], 120, BUCKET), "expires_in": 120}
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/documents/{source_id}/remove")
def remove_document(source_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
        if member["role"] not in MANAGERS:
            raise HTTPException(status_code=403, detail="Only an admin or attorney can remove firm documents.")
        row = conn.execute("delete from verdikt.research_sources where id = %s and firm_id is not null"
                           " returning storage_path", (source_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found.")
        result = _documents(conn, member)
    delete_file(row["storage_path"], BUCKET)      # after the record is gone: it can no longer be found or opened
    return result
