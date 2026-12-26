"""Server-only calls to Supabase with the secret key: accounts, sign-in links, files.

Never reachable from the browser. Every function fails loudly (SupabaseError)
rather than pretending something worked.
"""
from urllib.parse import quote

import httpx

from verdikt.config import settings
from verdikt.db import service_tx

BUCKET = "case-documents"


class SupabaseError(RuntimeError):
    pass


def _headers(extra: dict | None = None) -> dict:
    h = {"apikey": settings().supabase_secret_key}
    if extra:
        h.update(extra)
    return h


def ensure_user(email: str) -> str:
    """Return the account id for this email, creating a confirmed account if needed."""
    with service_tx() as conn:
        row = conn.execute("select id from auth.users where lower(email) = lower(%s)", (email,)).fetchone()
    if row:
        return str(row["id"])
    res = httpx.post(
        f"{settings().supabase_url}/auth/v1/admin/users",
        headers=_headers({"Content-Type": "application/json"}),
        json={"email": email, "email_confirm": True},
        timeout=20,
    )
    if res.status_code >= 300:
        raise SupabaseError(f"Could not create the account ({res.status_code}).")
    return res.json()["id"]


def send_sign_in_link(email: str, return_path: str) -> None:
    """Email a one-time sign-in link that brings the person back to return_path."""
    redirect = quote(f"{settings().frontend_url}{return_path}", safe="")
    res = httpx.post(
        f"{settings().supabase_url}/auth/v1/otp?redirect_to={redirect}",
        headers=_headers({"Content-Type": "application/json"}),
        json={"email": email, "create_user": False},
        timeout=20,
    )
    if res.status_code == 429:
        raise SupabaseError("Too many emails sent to this address. Please wait a minute and try again.")
    if res.status_code >= 300:
        raise SupabaseError(f"The sign-in email could not be sent ({res.status_code}).")


def upload_file(path: str, content: bytes, mime_type: str, bucket: str = BUCKET) -> None:
    res = httpx.post(
        f"{settings().supabase_url}/storage/v1/object/{bucket}/{quote(path)}",
        headers=_headers({"Content-Type": mime_type, "x-upsert": "false"}),
        content=content,
        timeout=60,
    )
    if res.status_code >= 300:
        raise SupabaseError(f"The file could not be stored ({res.status_code}).")


def download_file(path: str, bucket: str = BUCKET) -> bytes:
    res = httpx.get(f"{settings().supabase_url}/storage/v1/object/{bucket}/{quote(path)}", headers=_headers(), timeout=60)
    if res.status_code >= 300:
        raise SupabaseError(f"The stored file could not be opened ({res.status_code}).")
    return res.content


def delete_file(path: str, bucket: str = BUCKET) -> None:
    httpx.request(
        "DELETE",
        f"{settings().supabase_url}/storage/v1/object/{bucket}",
        headers=_headers({"Content-Type": "application/json"}),
        json={"prefixes": [path]},
        timeout=20,
    )


def signed_url(path: str, seconds: int = 120, bucket: str = BUCKET) -> str:
    """A link to view a stored file that stops working after `seconds`."""
    res = httpx.post(
        f"{settings().supabase_url}/storage/v1/object/sign/{bucket}/{quote(path)}",
        headers=_headers({"Content-Type": "application/json"}),
        json={"expiresIn": seconds},
        timeout=20,
    )
    if res.status_code >= 300:
        raise SupabaseError(f"Could not create a link to the file ({res.status_code}).")
    signed = res.json().get("signedURL") or res.json().get("signedUrl")
    return f"{settings().supabase_url}/storage/v1{signed}"
