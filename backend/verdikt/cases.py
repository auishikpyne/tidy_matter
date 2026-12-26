"""Cases, people on a case, invitations, document list and gate 2.

All queries run as the signed-in user (user_tx), so the tested database
access rules apply. The workflow rules (who may do what, in which step)
are enforced here, in code: this is the first piece of the workflow
controller.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from verdikt.auth import CurrentUser, current_user
from verdikt import crossmatch, filing, notify, workflow
from verdikt.doccheck.run import CHECK_STUCK
from verdikt.legal import documents, library
from verdikt.strategy.run import strategy_state
from verdikt.db import service_tx, user_tx
from verdikt.supabase_admin import SupabaseError, ensure_user, send_sign_in_link

router = APIRouter(prefix="/api/v2", tags=["cases"])

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------
def clean_email(v: str | None) -> str | None:
    """Trim and lower-case an email; None when empty. Raises if it is not an email."""
    if v is None or not v.strip():
        return None
    v = v.strip().lower()
    if not EMAIL.match(v):
        raise ValueError("That does not look like an email address.")
    return v


class PersonIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str | None = None

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name is required.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        return clean_email(v)


class EmailIn(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = clean_email(v)
        if v is None:
            raise ValueError("Enter an email address.")
        return v


class CaseIn(BaseModel):
    petitioner: PersonIn
    beneficiary: PersonIn
    title: str | None = Field(default=None, max_length=200)


class ChecklistItemIn(BaseModel):
    person_id: str
    name: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=1000)
    required: bool = True


class ChecklistItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=1000)
    required: bool | None = None
    removed: bool | None = None   # "remove" keeps the row (history) and marks it waived


class GateIn(BaseModel):
    decision: Literal["approved", "returned"]
    note: str | None = Field(default=None, max_length=2000)
    # Sending the list: "I have reviewed the answers and the case is ready for documents."
    confirmed: bool = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def staff_membership(conn: psycopg.Connection) -> dict:
    row = conn.execute(
        "select m.firm_id, m.role::text as role, f.clients_per_case "
        "from verdikt.firm_members m join verdikt.firms f on f.id = m.firm_id "
        "where m.user_id = auth.uid() and m.active limit 1"
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="Only firm staff can do this.")
    return row


def load_case(conn: psycopg.Connection, case_id: str) -> dict:
    try:
        row = conn.execute("select * from verdikt.cases where id = %s", (case_id,)).fetchone()
    except psycopg.errors.InvalidTextRepresentation:
        row = None
    if not row:
        # Same answer for "does not exist" and "belongs to another firm"
        raise HTTPException(status_code=404, detail="Case not found.")
    return row


def case_detail(conn: psycopg.Connection, case_id: str) -> dict:
    load_case(conn, case_id)                  # 404 first, for another firm's case
    flow = workflow.status(conn, case_id)     # where the case is now (saves the step if it changed)
    case = load_case(conn, case_id)
    people = conn.execute(
        "select p.id, p.role::text as role, p.full_name, p.email, p.portal_user_id is not null as has_portal_access, "
        "       i.last_sent_at as invited_at, p.followup_sent_at, p.followup_submitted_at, "
        "       (select count(*) from verdikt.messages m where m.person_id = p.id and m.sender = 'client' and m.read_at is null) as unread_messages, "
        "       (select max(d.submitted_at) from verdikt.documents d where d.person_id = p.id) as submitted_at "
        "from verdikt.case_people p left join verdikt.invitations i on i.case_person_id = p.id "
        "where p.case_id = %s order by p.role desc",
        (case_id,),
    ).fetchall()
    items = conn.execute(
        "select id, person_id, name, instructions, required, status::text as status, created_at, source_citation "
        "from verdikt.checklist_items where case_id = %s and status <> 'waived' order by created_at, id",
        (case_id,),
    ).fetchall()
    lib = library.load()
    for i in items:     # the official link for the law behind each document
        p = library.passage(i["source_citation"], lib, missing_ok=True) if i["source_citation"] else None
        i["source_url"] = p["read_url"] if p else None
    documents = conn.execute(
        "select id, person_id, checklist_item_id, original_filename, mime_type, size_bytes, "
        "       review_status::text as review_status, review_note, reviewed_at, uploaded_at, "
        f"       check_status, {CHECK_STUCK} as check_stuck, check_overall, check_result, checked_at "
        "from verdikt.documents where case_id = %s order by uploaded_at desc, id",
        (case_id,),
    ).fetchall()
    gates = conn.execute(
        "select g.gate::text as gate, g.decision::text as decision, g.note, g.decided_at, m.full_name as decided_by "
        "from verdikt.gate_decisions g left join verdikt.firm_members m on m.user_id = g.decided_by and m.firm_id = g.firm_id "
        "where g.case_id = %s order by g.decided_at desc",
        (case_id,),
    ).fetchall()
    latest_doclist = next((g for g in gates if g["gate"] == "document_list"), None)
    intake = conn.execute(
        "select exists (select 1 from verdikt.intake_messages where case_id = %(c)s and outcome = 'complete') as complete, "
        "(select count(*) from verdikt.facts where case_id = %(c)s and source_type = 'client_answer' and status = 'proposed' "
        "and field not like 'followup.%%') as to_check",
        {"c": case_id},
    ).fetchone()
    return {
        "case": {k: case[k] for k in ("id", "title", "case_type", "current_step", "created_at")},
        "people": people,
        "checklist": items,
        "documents": documents,
        "gates": gates,
        "document_list_approved": bool(latest_doclist and latest_doclist["decision"] == "approved"),
        "intake": {"complete": intake["complete"], "to_check": intake["to_check"]},
        "strategy": strategy_state(conn, case_id),
        "filing": filing.summary(conn, case_id),
        "workflow": flow,
    }


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------
@router.get("/cases")
def list_cases(user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        rows = conn.execute(
            """
            select c.id, c.title, c.current_step::text as current_step, c.created_at,
              (select coalesce(json_agg(json_build_object('role', p.role, 'full_name', p.full_name,
                        'has_portal_access', p.portal_user_id is not null) order by p.role desc), '[]'::json)
                 from verdikt.case_people p where p.case_id = c.id) as people,
              (select count(*) from verdikt.documents d where d.case_id = c.id and d.review_status = 'pending') as documents_to_review,
              (select count(*) from verdikt.checklist_items i where i.case_id = c.id and i.required
                  and i.status in ('requested', 'rejected')) as items_outstanding
            from verdikt.cases c
            order by c.created_at desc
            """
        ).fetchall()
        for r in rows:     # the controller says where each case is and whose turn it is
            flow = workflow.status(conn, str(r["id"]))
            r["current_step"], r["next"] = flow["step"], flow["next"]
            r["ready_to_file"] = flow["step"] == "ready_to_file"   # approved, and the package is unchanged
    return {"cases": rows}


@router.post("/cases", status_code=201)
def create_case(body: CaseIn, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
        title = body.title.strip() if body.title and body.title.strip() else body.beneficiary.full_name
        case = conn.execute(
            "insert into verdikt.cases (firm_id, title, created_by) values (%s, %s, auth.uid()) returning id",
            (member["firm_id"], title),
        ).fetchone()
        for role, person in (("petitioner", body.petitioner), ("beneficiary", body.beneficiary)):
            conn.execute(
                "insert into verdikt.case_people (case_id, firm_id, role, full_name, email) values (%s, %s, %s, %s, %s)",
                (case["id"], member["firm_id"], role, person.full_name, person.email),
            )
        return case_detail(conn, case["id"])


@router.get("/cases/{case_id}")
def get_case(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        return case_detail(conn, case_id)


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
@router.patch("/cases/{case_id}/people/{person_id}")
def change_email(case_id: str, person_id: str, body: EmailIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Add or correct a person's email. If they were invited, the old address loses access."""
    with user_tx(user) as conn:
        staff_membership(conn)
        load_case(conn, case_id)
        person = conn.execute(
            "select * from verdikt.case_people where id = %s and case_id = %s", (person_id, case_id)
        ).fetchone()
        if not person:
            raise HTTPException(status_code=404, detail="Person not found on this case.")
        if body.email != person["email"]:
            # Access belongs to an email address: a new address must be invited again.
            conn.execute("update verdikt.case_people set email = %s, portal_user_id = null where id = %s",
                         (body.email, person_id))
            conn.execute("update verdikt.invitations set email = %s, expires_at = now() where case_person_id = %s",
                         (body.email, person_id))
        return case_detail(conn, case_id)


@router.post("/cases/{case_id}/people/{person_id}/invite")
def invite_person(case_id: str, person_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
        load_case(conn, case_id)
        person = conn.execute(
            "select * from verdikt.case_people where id = %s and case_id = %s", (person_id, case_id)
        ).fetchone()
        if not person:
            raise HTTPException(status_code=404, detail="Person not found on this case.")
        if not person["email"]:
            raise HTTPException(status_code=400, detail="Add an email address for this person first.")
        if member["clients_per_case"] == 1:
            other = conn.execute(
                "select 1 from verdikt.case_people where case_id = %s and id <> %s and portal_user_id is not null",
                (case_id, person_id),
            ).fetchone()
            if other:
                raise HTTPException(status_code=409, detail="Your firm invites one client per case, and another person on this case already has access.")
        email = person["email"]

    try:
        account_id = ensure_user(email)
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=str(e))

    # Must look across ALL firms, which the user's own access rules cannot see.
    # Safe: the caller's right to invite was checked above, and only a yes/no leaves this query.
    with service_tx() as conn:
        is_staff = conn.execute(
            "select exists(select 1 from verdikt.firm_members where user_id = %s) as staff", (account_id,)
        ).fetchone()["staff"]
    with user_tx(user) as conn:
        if is_staff:
            raise HTTPException(status_code=409, detail="This email belongs to firm staff. Clients need their own email address.")
        conn.execute("update verdikt.case_people set portal_user_id = %s where id = %s", (account_id, person_id))
        conn.execute(
            """
            insert into verdikt.invitations (firm_id, kind, email, case_person_id, expires_at, last_sent_at, created_by)
            values (%s, 'client', %s, %s, now() + interval '30 days', now(), auth.uid())
            on conflict (case_person_id) where case_person_id is not null
            do update set email = excluded.email, last_sent_at = now(), expires_at = now() + interval '30 days'
            """,
            (member["firm_id"], email, person_id),
        )

    # Send the email last: if anything above failed, nothing was sent.
    try:
        send_sign_in_link(email, "/client/dashboard")
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=f"Access was granted, but {e} Use 'Resend invitation' to try again.")

    with user_tx(user) as conn:
        return case_detail(conn, case_id)


# ---------------------------------------------------------------------------
# Document list (checklist) and gate 2
# ---------------------------------------------------------------------------
def _add_documents(conn, case_id: str, firm_id: str, docs: list[dict]) -> None:
    """Put documents on the list for the right person. Items already on the list are skipped."""
    people = {p["role"]: p["id"] for p in conn.execute(
        "select id, role::text as role from verdikt.case_people where case_id = %s", (case_id,)).fetchall()}
    existing = {(r["person_id"], r["name"].lower()) for r in conn.execute(
        "select person_id, name from verdikt.checklist_items where case_id = %s and status <> 'waived'", (case_id,)).fetchall()}
    for d in docs:
        pid = people.get(d["role"])
        if pid is None or (pid, d["name"].lower()) in existing:
            continue
        conn.execute(
            "insert into verdikt.checklist_items (case_id, firm_id, person_id, name, instructions, required, source_citation) "
            "values (%s, %s, %s, %s, %s, %s, %s)",
            (case_id, firm_id, pid, d["name"], d["instructions"], d["required"], d["citation"]),
        )
        existing.add((pid, d["name"].lower()))


def recommendation(conn, case_id: str) -> dict:
    """The documents the accepted strategy calls for, each with the law that asks for it.
    Empty until the lawyer accepts the strategy on the answers as they are now."""
    case = load_case(conn, case_id)
    st = strategy_state(conn, case_id)
    ready = bool(st["confirmed"] and not st["stale"])
    out = {"ready": ready, "documents": [], "notes": documents.notes(case["case_type"])}
    if not ready:
        return out
    snapshot = conn.execute("select snapshot from verdikt.strategies where id = %s", (st["latest_id"],)).fetchone()["snapshot"]
    facts = {u["field"]: u["value"] for u in snapshot["facts"]}
    on_list = {(r["role"], r["name"].lower()) for r in conn.execute(
        "select p.role::text as role, i.name from verdikt.checklist_items i join verdikt.case_people p on p.id = i.person_id "
        "where i.case_id = %s and i.status <> 'waived'", (case_id,)).fetchall()}
    out["documents"] = [{**d, "on_list": (d["role"], d["name"].lower()) in on_list}
                        for d in documents.recommend(case["case_type"], facts)]
    return out


@router.get("/cases/{case_id}/crossmatch")
def get_cross_match(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """Agent 4: does the same detail say the same thing in the record, the answers and the documents? Code only."""
    with user_tx(user) as conn:
        me = staff_membership(conn)
        load_case(conn, case_id)            # 404 for another firm's case
        return {**crossmatch.for_case(conn, case_id), "can_review": me["role"] in ("admin", "attorney")}


class DetailReviewIn(BaseModel):
    values_hash: str = Field(pattern=r"^[0-9a-f]{64}$")   # the values the lawyer saw
    note: str = Field(max_length=2000)


@router.post("/cases/{case_id}/crossmatch/{check_id}/review")
def review_detail(case_id: str, check_id: str, body: DetailReviewIn, user: CurrentUser = Depends(current_user)) -> dict:
    """A lawyer looked at one detail that differs, needs a check, or has an unsure reading, and says why it is fine
    or what was done. It counts only for the values shown; it chooses no value and changes no fact."""
    note = body.note.strip()
    if not note:
        raise HTTPException(status_code=400, detail="Write a short note: why this is fine, or what you did.")
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in ("admin", "attorney"):
            raise HTTPException(status_code=403, detail="Only an attorney or admin can mark a detail as looked at.")
        case = load_case(conn, case_id)
        current = crossmatch.for_case(conn, case_id)
        check = next((c for c in current["checks"] if c["id"] == check_id), None)
        if not check:
            raise HTTPException(status_code=404, detail="This detail is not compared for this case.")
        if check["values_hash"] != body.values_hash:
            raise HTTPException(status_code=409, detail="The values changed since you opened this. Look at them again.")
        if not check["needs_review"]:
            raise HTTPException(status_code=409, detail="This detail does not need a look.")
        if check["review"]:
            raise HTTPException(status_code=409, detail="This detail was already looked at for these values.")
        try:
            conn.execute(
                "insert into verdikt.crossmatch_reviews (case_id, firm_id, check_id, values_hash, note, reviewed_by) "
                "values (%s, %s, %s, %s, %s, auth.uid())", (case_id, case["firm_id"], check_id, body.values_hash, note))
        except psycopg.errors.InsufficientPrivilege:
            raise HTTPException(status_code=403, detail="Your role cannot mark a detail as looked at.")
        return {**crossmatch.for_case(conn, case_id), "can_review": True}


@router.get("/cases/{case_id}/documents/recommended")
def get_recommended_documents(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        return recommendation(conn, case_id)


class RecommendedIn(BaseModel):
    ids: list[str] | None = None        # which recommended documents to add; all of them if empty


@router.post("/cases/{case_id}/checklist/recommended")
def add_recommended_documents(case_id: str, body: RecommendedIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Add the documents the accepted strategy recommends (all, or the ones named)."""
    with user_tx(user) as conn:
        member = staff_membership(conn)
        rec = recommendation(conn, case_id)
        if not rec["ready"]:
            raise HTTPException(status_code=409, detail="Accept the strategy first (Strategy tab).")
        docs = [d for d in rec["documents"] if body.ids is None or d["id"] in body.ids]
        _add_documents(conn, case_id, member["firm_id"], docs)
        return case_detail(conn, case_id)


@router.post("/cases/{case_id}/checklist/standard")
def add_standard_list(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """Every document this case type can need, without looking at the answers. Items already on the list are skipped."""
    with user_tx(user) as conn:
        member = staff_membership(conn)
        case = load_case(conn, case_id)
        docs = documents.recommend(case["case_type"], {})
        if not docs:
            raise HTTPException(status_code=400, detail="No document list exists for this case type yet.")
        _add_documents(conn, case_id, member["firm_id"], docs)
        return case_detail(conn, case_id)


@router.post("/cases/{case_id}/checklist", status_code=201)
def add_checklist_item(case_id: str, body: ChecklistItemIn, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
        load_case(conn, case_id)
        try:
            conn.execute(
                "insert into verdikt.checklist_items (case_id, firm_id, person_id, name, instructions, required) "
                "values (%s, %s, %s, %s, %s, %s)",
                (case_id, member["firm_id"], body.person_id, body.name.strip(), body.instructions, body.required),
            )
        except (psycopg.errors.ForeignKeyViolation, psycopg.errors.InvalidTextRepresentation):
            raise HTTPException(status_code=400, detail="That person is not on this case.")
        return case_detail(conn, case_id)


@router.patch("/checklist/{item_id}")
def edit_checklist_item(item_id: str, body: ChecklistItemPatch, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        try:
            item = conn.execute("select * from verdikt.checklist_items where id = %s", (item_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            item = None
        if not item:
            raise HTTPException(status_code=404, detail="Document request not found.")
        updates = {}
        if body.name is not None:
            updates["name"] = body.name.strip()
        if body.instructions is not None:
            updates["instructions"] = body.instructions
        if body.required is not None:
            updates["required"] = body.required
        if body.removed:
            updates["status"] = "waived"
        if updates:
            sets = ", ".join(f"{k} = %s" for k in updates)
            conn.execute(f"update verdikt.checklist_items set {sets} where id = %s", (*updates.values(), item_id))
        return case_detail(conn, item["case_id"])


@router.post("/cases/{case_id}/gates/document_list")
def decide_document_list(case_id: str, body: GateIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Gate 2: a person approves the document list (or sends it back with a note)."""
    with user_tx(user) as conn:
        staff_membership(conn)
        case = load_case(conn, case_id)
        if body.decision == "approved":
            count = conn.execute(
                "select count(*) as n from verdikt.checklist_items where case_id = %s and status <> 'waived'", (case_id,)
            ).fetchone()["n"]
            if count == 0:
                raise HTTPException(status_code=400, detail="Add at least one document to the list before sending it.")
            # The lawyer decides the case is ready for documents only after the interview is
            # finished and every answer has been checked. Until then the client sees no list.
            finished = conn.execute(
                "select exists (select 1 from verdikt.intake_messages where case_id = %s and outcome = 'complete') as ok",
                (case_id,),
            ).fetchone()["ok"]
            if not finished:
                raise HTTPException(status_code=409, detail="The client has not finished the interview yet.")
            unchecked = conn.execute(
                "select count(*) as n from verdikt.facts where case_id = %s and source_type = 'client_answer' and status = 'proposed' "
                "and field not like 'followup.%%'",
                (case_id,),
            ).fetchone()["n"]
            if unchecked:
                raise HTTPException(status_code=409, detail=f"Check every interview answer first ({unchecked} left).")
            # Gate 1 comes first: the lawyer confirmed the latest strategy, on the answers as they are now.
            strat = strategy_state(conn, case_id)
            if not strat["confirmed"]:
                raise HTTPException(status_code=409, detail="Confirm the strategy first (Strategy tab).")
            if strat["stale"]:
                raise HTTPException(status_code=409, detail=("The law rules" if strat["stale_why"] == "rules" else "Checked answers") +
                                                            " changed after the strategy was confirmed. "
                                                            "Prepare and confirm the strategy again.")
        elif not (body.note and body.note.strip()):
            raise HTTPException(status_code=400, detail="Say why the list is being sent back.")
        try:
            conn.execute(
                "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by) "
                "values (%s, %s, 'document_list', %s, %s, auth.uid())",
                (case_id, case["firm_id"], body.decision,
                 body.note or ("Reviewed the answers; case ready for documents." if body.decision == "approved" else None)),
            )
        except psycopg.errors.InsufficientPrivilege:
            raise HTTPException(status_code=403, detail="Your role cannot approve the document list.")
        detail = case_detail(conn, case_id)
    if body.decision == "approved":      # after the decision is saved: tell each client their list is ready
        for p in detail["people"]:
            notify.notify(case_id, str(p["id"]), "list_sent", "client")
    return detail
