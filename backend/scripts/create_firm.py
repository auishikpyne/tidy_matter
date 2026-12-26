"""Create a firm and its first admin (an attorney who can add staff).

Nobody can register themselves in Verdikt. Firms are created with this
script; everyone else joins by invitation.

Usage (from the backend folder):
    ~/miniconda3/envs/agent/bin/python scripts/create_firm.py \
        --firm "Example Immigration Law" --name "Jane Attorney" --email jane@example.com

The admin then signs in with an email link; no password is set here.
"""
import argparse
import os
import sys

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from verdikt.config import settings  # noqa: E402
from verdikt.db import service_tx  # noqa: E402


def find_or_create_user(email: str) -> str:
    """Return the Supabase user id for this email, creating the account if needed."""
    with service_tx() as conn:
        row = conn.execute("select id from auth.users where lower(email) = lower(%s)", (email,)).fetchone()
    if row:
        return str(row["id"])

    secret = os.getenv("SUPABASE_SECRET_KEY")
    if not secret:
        sys.exit("SUPABASE_SECRET_KEY is not set in backend/.env; it is needed to create the account.")
    res = httpx.post(
        f"{settings().supabase_url}/auth/v1/admin/users",
        headers={"apikey": secret, "Content-Type": "application/json"},
        json={"email": email, "email_confirm": True},
        timeout=20,
    )
    if res.status_code >= 300:
        sys.exit(f"Could not create the account ({res.status_code}): {res.text[:200]}")
    return res.json()["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--firm", required=True, help="Firm name")
    parser.add_argument("--name", required=True, help="Admin's full name")
    parser.add_argument("--email", required=True, help="Admin's email (they sign in with an email link)")
    parser.add_argument("--clients-per-case", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()

    user_id = find_or_create_user(args.email.strip())

    with service_tx() as conn:
        existing = conn.execute(
            "select f.name from verdikt.firm_members m join verdikt.firms f on f.id = m.firm_id where m.user_id = %s",
            (user_id,),
        ).fetchone()
        if existing:
            sys.exit(f"{args.email} already belongs to the firm '{existing['name']}'. Nothing changed.")

        firm = conn.execute(
            "insert into verdikt.firms (name, clients_per_case) values (%s, %s) returning id",
            (args.firm.strip(), args.clients_per_case),
        ).fetchone()
        conn.execute(
            "insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'admin', %s)",
            (firm["id"], user_id, args.name.strip()),
        )

    print(f"Created firm '{args.firm}' (id {firm['id']}).")
    print(f"{args.name} <{args.email}> is its admin. They sign in at /firm/login with an email link.")


if __name__ == "__main__":
    main()
