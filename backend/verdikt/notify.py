"""Notices to clients and to the firm: a row for the dashboards, and an email when the client needs to act.

Emails never contain case details: they only say something is waiting and ask the
person to sign in. Sending an email never blocks or undoes the action itself:
if it fails, the notice is still on the dashboard and the failure is logged.

How email is sent (backend/.env):
  EMAIL_PROVIDER=mailpit   local test mailbox (the default when Supabase runs locally);
                           see the emails at http://127.0.0.1:54324
  EMAIL_PROVIDER=smtp      any email provider with SMTP: SMTP_HOST, SMTP_PORT, SMTP_USER,
                           SMTP_PASSWORD, EMAIL_FROM
  EMAIL_PROVIDER=off       no emails (dashboard notices only)
"""
import os
import smtplib
from email.message import EmailMessage

import httpx

from verdikt.config import settings
from verdikt.db import service_tx

MESSAGE_EMAIL_GAP_MINUTES = 15     # at most one "new message" email per client in this time

# kind -> (subject, text). Plain words, no case details.
CLIENT_EMAILS = {
    "list_sent": ("Your document list is ready",
                  "Your law firm, {firm}, has sent the list of documents they need from you.\n\n"
                  "Please sign in to see the list and upload your documents:\n{link}"),
    "all_accepted": ("All your documents are accepted",
                     "Good news: {firm} has received and accepted all your documents.\n\n"
                     "You do not need to do anything now. Sign in any time to see your case:\n{link}"),
    "followup_sent": ("Your law firm needs a few more details",
                      "{firm} needs a few more details from you: your addresses, work and parents.\n\n"
                      "Please sign in to answer the questions:\n{link}"),
    "new_message": ("New message from your law firm",
                    "{firm} has sent you a message about your case.\n\nPlease sign in to read it and reply:\n{link}"),
}


def _provider() -> str:
    p = os.getenv("EMAIL_PROVIDER", "").strip().lower()
    if p:
        return p
    local = settings().supabase_url.startswith(("http://127.0.0.1", "http://localhost"))
    return "mailpit" if local else "off"


def send_email(to: str, subject: str, text: str) -> bool:
    """Send one plain email. True if it was handed to the provider."""
    provider = _provider()
    sender = os.getenv("EMAIL_FROM", "Tidy Matter <no-reply@tidymatter.test>")
    try:
        if provider == "mailpit":
            name, _, addr = sender.rpartition("<")
            res = httpx.post(os.getenv("MAILPIT_URL", "http://127.0.0.1:54324") + "/api/v1/send", timeout=10, json={
                "From": {"Email": addr.rstrip(">").strip() or sender, "Name": name.strip()},
                "To": [{"Email": to}], "Subject": subject, "Text": text})
            return res.status_code == 200
        if provider == "smtp":
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = sender, to, subject
            msg.set_content(text)
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                s.send_message(msg)
            return True
        return False
    except Exception as e:  # noqa: BLE001  an email failure must never undo the action
        print(f"[email] could not send '{subject}': {type(e).__name__}: {e}")
        return False


def notify(case_id: str, person_id: str, kind: str, audience: str) -> None:
    """Record a notice; email the client when they need to act. Runs as the backend service."""
    with service_tx() as conn:
        p = conn.execute(
            "select p.email, p.portal_user_id, c.firm_id, f.name as firm from verdikt.case_people p "
            "join verdikt.cases c on c.id = p.case_id join verdikt.firms f on f.id = c.firm_id "
            "where p.id = %s and p.case_id = %s", (person_id, case_id)).fetchone()
        if not p:
            return
        if kind == "all_accepted" and conn.execute(
                "select 1 from verdikt.notifications where person_id = %s and kind = 'all_accepted'", (person_id,)).fetchone():
            return                                   # said once is enough
        # A client who cannot sign in gets no email; the notice waits on their dashboard.
        email = audience == "client" and kind in CLIENT_EMAILS and p["email"] and p["portal_user_id"]
        if email and kind == "new_message" and conn.execute(
                "select 1 from verdikt.notifications where person_id = %s and kind = 'new_message' and audience = 'client' "
                "and emailed_at > now() - make_interval(mins => %s) and read_at is null",
                (person_id, MESSAGE_EMAIL_GAP_MINUTES)).fetchone():
            email = False                            # they already have an unread message email
        note_id = conn.execute(
            "insert into verdikt.notifications (case_id, firm_id, person_id, audience, kind) values (%s, %s, %s, %s, %s) returning id",
            (case_id, p["firm_id"], person_id, audience, kind)).fetchone()["id"]
    if email:
        subject, text = CLIENT_EMAILS[kind]
        link = settings().frontend_url + "/client/login"
        if send_email(p["email"], subject, text.format(firm=p["firm"], link=link)):
            with service_tx() as conn:
                conn.execute("update verdikt.notifications set emailed_at = now() where id = %s", (note_id,))


def check_all_accepted(case_id: str) -> None:
    """After a review: if every required document the client uploads (theirs and their family's) is accepted
    and nothing waits, tell the client once."""
    with service_tx() as conn:
        client = conn.execute("select id from verdikt.case_people where case_id = %s and portal_user_id is not null "
                              "order by created_at limit 1", (case_id,)).fetchone()
        if not client:
            return
        row = conn.execute(
            "select count(*) filter (where i.required) as required, "
            "count(*) filter (where i.required and i.status = 'accepted') as accepted, "
            "count(*) filter (where i.status = 'uploaded') as waiting "
            "from verdikt.checklist_items i join verdikt.case_people p on p.id = i.person_id "
            "where i.case_id = %s and i.status <> 'waived' and (p.id = %s or p.portal_user_id is null)",
            (case_id, client["id"])).fetchone()
    if row["required"] and row["accepted"] == row["required"] and row["waiting"] == 0:
        notify(case_id, str(client["id"]), "all_accepted", "client")
