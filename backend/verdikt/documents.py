"""Client uploads, the client's view of their case, and staff review of documents.

Upload rules:
  * only document requests of the client, or of family on the case without a sign-in of their own,
    only after the list is approved (gate 2);
  * file type checked by name AND by the file's first bytes; 25 MB limit;
  * stored in the private bucket under <firm>/<case>/<document>/<name>, with a checksum;
  * if anything fails after storing, the stored file is removed again.
"""
import hashlib
import uuid
from typing import Literal

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from file_safety import CASE_DOC_EXTENSIONS, MAX_UPLOAD_BYTES, check_extension, safe_filename
from verdikt.auth import CurrentUser, current_user
from verdikt.cases import case_detail, staff_membership
from verdikt import notify
from verdikt.db import service_tx, user_tx
from verdikt.doccheck.run import CHECK_STUCK, run_check
from verdikt.intake_api import intake_complete
from verdikt.supabase_admin import SupabaseError, delete_file, download_file, signed_url, upload_file

router = APIRouter(prefix="/api/v2", tags=["documents"])

MIME_BY_EXT = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".webp": "image/webp",
}


def content_matches(ext: str, head: bytes) -> bool:
    """Does the file really start the way this type of file starts?"""
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext in (".tif", ".tiff"):
        return head[:4] in (b"II*\x00", b"MM\x00*")
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False


def document_list_approved(conn: psycopg.Connection, case_id) -> bool:
    # A database function: clients may learn yes/no, but not read the gate decisions themselves.
    return bool(conn.execute("select verdikt.document_list_approved(%s) as ok", (case_id,)).fetchone()["ok"])


def _client_view(doc: dict) -> dict:
    """The client sees only the plain messages meant for them, never the firm's notes or the fields read."""
    result = doc.pop("check_result") or {}
    doc["check_messages"] = [
        {"level": f["level"], "message": f["message"]}
        for f in result.get("findings", []) if f.get("message")
    ]
    # A check that was cut off is the firm's to restart: the client is not kept waiting for it.
    doc["checking"] = doc.pop("check_status") == "pending" and not doc.pop("check_stuck")
    return doc


# ---------------------------------------------------------------------------
# Client side
# ---------------------------------------------------------------------------
@router.get("/me/case")
def my_case(user: CurrentUser = Depends(current_user)) -> dict:
    """What a client sees: their firm, their case, and the document requests they upload for: their own, and
    those of family on the case who have no sign-in (one client per case uploads for everyone)."""
    with user_tx(user) as conn:
        person = conn.execute(
            "select p.id, p.case_id, p.role::text as role, p.full_name, p.followup_sent_at, p.followup_submitted_at, c.title, c.current_step::text as current_step, f.name as firm_name "
            "from verdikt.case_people p join verdikt.cases c on c.id = p.case_id join verdikt.firms f on f.id = c.firm_id "
            "where p.portal_user_id = auth.uid() order by p.created_at limit 1"
        ).fetchone()
        if not person:
            raise HTTPException(status_code=404, detail="Your account is not linked to a case yet.")

        approved = document_list_approved(conn, person["case_id"])
        interview_done = intake_complete(person["case_id"])
        items, documents = [], []
        # Order for the client: first the interview, then documents once the firm has approved the list.
        if approved and interview_done:
            # The client's own requests first, then those of family on the case who have no sign-in.
            items = conn.execute(
                "select i.id, i.person_id, i.name, i.instructions, i.required, i.status::text as status "
                "from verdikt.checklist_items i "
                "where i.person_id in (select verdikt.my_document_person_ids()) and i.status <> 'waived' "
                "order by (i.person_id = %s) desc, i.person_id, i.required desc, i.created_at, i.id",
                (person["id"],),
            ).fetchall()
            documents = [_client_view(d) for d in conn.execute(
                "select id, checklist_item_id, original_filename, review_status::text as review_status, review_note, uploaded_at, "
                f"submitted_at, check_status, {CHECK_STUCK} as check_stuck, check_result from verdikt.documents "
                "where person_id in (select verdikt.my_document_person_ids()) and withdrawn_at is null "
                "order by uploaded_at desc, id",
            ).fetchall()]
        _name_people(items)
        notices = conn.execute(
            "select id, kind, created_at from verdikt.notifications where person_id = %s and audience = 'client' "
            "and read_at is null and kind <> 'new_message' order by created_at desc", (person["id"],)).fetchall()
        unread = conn.execute(
            "select count(*) as n from verdikt.messages where person_id = %s and sender = 'firm' and read_at is null",
            (person["id"],)).fetchone()["n"]
    return {
        "firm_name": person["firm_name"],
        "case": {"title": person["title"], "current_step": person["current_step"]},
        "person": {"id": person["id"], "role": person["role"], "full_name": person["full_name"]},
        "intake_complete": interview_done,
        "document_list_ready": approved and interview_done,
        "checklist": items,
        "documents": documents,
        "submit": submit_state(items, documents, person["id"]),
        "notices": notices,
        "unread_messages": unread,
        "followup": {"sent_at": person["followup_sent_at"], "submitted_at": person["followup_submitted_at"]},
    }


def _name_people(items: list[dict]) -> None:
    """Add each request's person name and role. The client may read only their own person record, so the names
    are looked up as the service, and only for people whose requests the client was already allowed to see."""
    ids = list({i["person_id"] for i in items})
    if not ids:
        return
    with service_tx() as conn:
        people = {r["id"]: r for r in conn.execute(
            "select id, full_name, role::text as role from verdikt.case_people where id = any(%s)", (ids,))}
    for i in items:
        i["person_name"], i["person_role"] = people[i["person_id"]]["full_name"], people[i["person_id"]]["role"]


def submit_state(items: list[dict], documents: list[dict], me=None) -> dict:
    """Can the client send their documents to the firm now? Every required document needs a file
    (one the firm has not rejected), and there must be something new to send.
    A family member's document is named with their first name, e.g. "Passport (photo page) for Sadia"."""
    live = {d["checklist_item_id"] for d in documents if d["review_status"] != "rejected"}

    def label(i: dict) -> str:
        if me is None or i.get("person_id") in (None, me):
            return i["name"]
        return f'{i["name"]} for {(i.get("person_name") or "").split(" ")[0]}'.strip()
    missing = [label(i) for i in items if i["required"] and i["status"] != "accepted" and i["id"] not in live]
    new = [d for d in documents if d["submitted_at"] is None]
    sent = [d["submitted_at"] for d in documents if d["submitted_at"] is not None]
    return {"new_files": len(new), "missing": missing, "can_submit": bool(new) and not missing,
            "last_submitted_at": max(sent) if sent else None}


@router.post("/me/documents", status_code=201)
async def upload_my_document(
    background: BackgroundTasks,
    checklist_item_id: str = Form(...),
    file: UploadFile = File(...),
    user: CurrentUser = Depends(current_user),
) -> dict:
    # 1. Which request is this for, and may this client upload to it?
    with user_tx(user) as conn:
        try:
            item = conn.execute(
                "select i.*, i.status::text as status_text from verdikt.checklist_items i "
                "where i.id = %s and i.person_id in (select verdikt.my_document_person_ids())",
                (checklist_item_id,),
            ).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            item = None
        if not item:
            raise HTTPException(status_code=404, detail="Document request not found.")
        if not document_list_approved(conn, item["case_id"]):
            raise HTTPException(status_code=409, detail="Your law firm has not finalized your document list yet.")
        if not intake_complete(item["case_id"]):
            raise HTTPException(status_code=409, detail="Please finish the questions about your case first.")
        if item["status_text"] in ("accepted", "waived"):
            raise HTTPException(status_code=409, detail="This document has already been accepted. Contact your law firm if you need to change it.")

    # 2. Check the file itself
    display_name = safe_filename(file.filename)
    ext = check_extension(display_name, CASE_DOC_EXTENSIONS)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 25 MB.")
    if not content:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if not content_matches(ext, content[:16]):
        raise HTTPException(status_code=415, detail="This file's contents do not match its type. Please upload a real PDF or photo.")

    # 3. Store it, then record it. If recording fails, remove the stored file.
    doc_id = str(uuid.uuid4())
    path = f"{item['firm_id']}/{item['case_id']}/{doc_id}/{display_name}"
    try:
        upload_file(path, content, MIME_BY_EXT[ext])
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=f"{e} Please try again.")
    try:
        with user_tx(user) as conn:
            conn.execute(
                "insert into verdikt.documents (id, case_id, firm_id, person_id, checklist_item_id, storage_path, "
                "original_filename, mime_type, size_bytes, sha256, uploaded_by) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, auth.uid())",
                (doc_id, item["case_id"], item["firm_id"], item["person_id"], item["id"], path,
                 display_name, MIME_BY_EXT[ext], len(content), hashlib.sha256(content).hexdigest()),
            )
    except Exception:
        delete_file(path)
        raise
    # 4. Check it with Agent 3 after answering: the client sees "Checking..." and then the result.
    background.add_task(run_check_safely, doc_id, content)
    return my_case(user)


def _my_person(conn) -> dict:
    p = conn.execute("select id, case_id from verdikt.case_people where portal_user_id = auth.uid() "
                     "order by created_at limit 1").fetchone()
    if not p:
        raise HTTPException(status_code=404, detail="Your account is not linked to a case yet.")
    return p


@router.post("/me/documents/submit")
def submit_my_documents(user: CurrentUser = Depends(current_user)) -> dict:
    """The client sends their new files to the law firm. Before this, the firm does not see them."""
    with user_tx(user) as conn:
        person = _my_person(conn)
        state = my_case(user)["submit"]
        if state["missing"]:
            raise HTTPException(status_code=409, detail="Please upload these first: " + "; ".join(state["missing"]) + ".")
        if not state["new_files"]:
            raise HTTPException(status_code=409, detail="There is nothing new to send.")
        sent = conn.execute(
            "update verdikt.documents set submitted_at = now() "
            "where person_id in (select verdikt.my_document_person_ids()) and submitted_at is null "
            "and withdrawn_at is null returning checklist_item_id").fetchall()
        items = list({r["checklist_item_id"] for r in sent if r["checklist_item_id"]})
        # Each request with a new file now waits for the firm (an accepted one stays accepted).
        conn.execute("update verdikt.checklist_items set status = 'uploaded' where id = any(%s) and status <> 'accepted'",
                     (items,))
    notify.notify(str(person["case_id"]), str(person["id"]), "documents_submitted", "firm")
    return my_case(user)


@router.post("/me/documents/{document_id}/withdraw")
def withdraw_my_document(document_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """Remove a file the client has not sent yet. It is kept on record, but nobody sees it or uses it."""
    with user_tx(user) as conn:
        _my_person(conn)
        try:
            row = conn.execute(
                "update verdikt.documents set withdrawn_at = now() where id = %s "
                "and person_id in (select verdikt.my_document_person_ids()) "
                "and submitted_at is null and withdrawn_at is null returning id", (document_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            row = None
        if not row:
            raise HTTPException(status_code=409, detail="This file was already sent to your law firm, so it cannot be removed.")
    with service_tx() as conn:   # its readings are no longer used for anything
        conn.execute("update verdikt.facts set status = 'superseded' where source_document_id = %s and status = 'proposed'",
                     (document_id,))
    return my_case(user)


@router.post("/me/notifications/read")
def read_my_notices(user: CurrentUser = Depends(current_user)) -> dict:
    """The client closed the notices on their dashboard."""
    with user_tx(user) as conn:
        person = _my_person(conn)
        conn.execute("update verdikt.notifications set read_at = now() where person_id = %s and audience = 'client' "
                     "and read_at is null and kind <> 'new_message'", (person["id"],))
    return my_case(user)


def run_check_safely(document_id: str, content: bytes) -> None:
    try:
        run_check(document_id, content)
    except Exception as e:  # noqa: BLE001  never crash the server; the document stays visible to staff
        print(f"[doc check] {document_id}: {type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# Viewing and review
# ---------------------------------------------------------------------------
@router.get("/documents/{document_id}/link")
def document_link(document_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """A link to view the file that stops working after 2 minutes. Staff of the firm, or the client who owns it."""
    with user_tx(user) as conn:
        try:
            doc = conn.execute("select storage_path from verdikt.documents where id = %s", (document_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            doc = None
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        return {"url": signed_url(doc["storage_path"], 120), "expires_in": 120}
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/documents/{document_id}/check-again")
def check_again(document_id: str, background: BackgroundTasks, user: CurrentUser = Depends(current_user)) -> dict:
    """Staff start the automatic check again, when it was cut off or could not finish."""
    with user_tx(user) as conn:
        staff_membership(conn)
        try:
            doc = conn.execute("select id, case_id, storage_path from verdikt.documents where id = %s", (document_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            doc = None
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        content = download_file(doc["storage_path"])
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=f"{e} Please try again.")
    with service_tx() as conn:      # only the backend writes check results; one press starts one check
        started = conn.execute(
            f"update verdikt.documents set check_status = 'pending', check_started_at = now() "
            f"where id = %s and (check_status = 'failed' or {CHECK_STUCK}) returning id", (document_id,)).fetchone()
    if not started:
        raise HTTPException(status_code=409, detail="This document is being checked now, or its check is already finished.")
    background.add_task(run_check_safely, document_id, content)
    with user_tx(user) as conn:
        return case_detail(conn, doc["case_id"])


class ReviewIn(BaseModel):
    decision: Literal["verified", "rejected", "needs_review"]
    note: str | None = Field(default=None, max_length=2000)
    need_new_file: bool | None = None      # only when rejecting while another file for the same request is accepted


@router.post("/documents/{document_id}/review")
def review_document(document_id: str, body: ReviewIn, user: CurrentUser = Depends(current_user)) -> dict:
    """A person verifies or rejects an uploaded document. Rejections go back to the client with the reason."""
    if body.decision == "rejected" and not (body.note and body.note.strip()):
        raise HTTPException(status_code=400, detail="Tell the client why, so they can fix it.")
    with user_tx(user) as conn:
        staff_membership(conn)
        try:
            doc = conn.execute("select * from verdikt.documents where id = %s", (document_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            doc = None
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        # One request can hold several files (a spare copy, or the two sides of a card), so its state never follows
        # from this one file alone when another file is already accepted.
        other_accepted = bool(doc["checklist_item_id"]) and conn.execute(
            "select exists (select 1 from verdikt.documents where checklist_item_id = %s and id <> %s "
            "and review_status = 'verified' and submitted_at is not null and withdrawn_at is null) as yes",
            (doc["checklist_item_id"], document_id)).fetchone()["yes"]
        if body.decision == "rejected" and other_accepted and body.need_new_file is None:
            raise HTTPException(status_code=409, detail="Another file for this request is already accepted. "
                                                        "Choose if you still need a new file from the client.")
        conn.execute(
            "update verdikt.documents set review_status = %s, review_note = %s, reviewed_by = auth.uid(), reviewed_at = now() "
            "where id = %s",
            (body.decision, body.note.strip() if body.note else None, document_id),
        )
        if doc["checklist_item_id"]:
            item_status = {"verified": "accepted", "rejected": "rejected", "needs_review": "uploaded"}[body.decision]
            if other_accepted and not (body.decision == "rejected" and body.need_new_file):
                item_status = "accepted"
            conn.execute("update verdikt.checklist_items set status = %s where id = %s", (item_status, doc["checklist_item_id"]))
        detail = case_detail(conn, doc["case_id"])
    if body.decision == "verified":       # the last accepted document: tell the client once
        notify.check_all_accepted(str(doc["case_id"]))
    return detail
