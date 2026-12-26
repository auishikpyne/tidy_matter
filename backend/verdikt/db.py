"""Database access.

Two ways in, and the name says which one you are using:

  user_tx(user)  Runs as that user. The database access rules (tested in
                 supabase/tests/database/verdikt_access.test.sql) apply,
                 so a bug in an endpoint still cannot show one firm's data
                 to another.

  service_tx()   Runs as the backend itself and skips the access rules.
                 Only for AI agents, background jobs and setup scripts.
                 Whoever uses it must check permissions in code first.
"""
import json
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from verdikt.auth import CurrentUser
from verdikt.config import settings

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            settings().database_url,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            # Test each connection before handing it out, so a database restart or
            # cloud maintenance does not leave the backend failing on dead connections.
            check=ConnectionPool.check_connection,
            open=True,
        )
    return _pool


@contextmanager
def user_tx(user: CurrentUser) -> Iterator[psycopg.Connection]:
    """One transaction run as `user`. Everything inside commits together or not at all."""
    with pool().connection() as conn, conn.transaction():
        # "local" settings end with the transaction, so a pooled connection
        # never carries one user's identity into the next request.
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(user.claims),))
        conn.execute("set local role authenticated")
        yield conn


@contextmanager
def service_tx() -> Iterator[psycopg.Connection]:
    """One transaction as the backend service. Skips access rules: check permissions yourself."""
    with pool().connection() as conn, conn.transaction():
        yield conn
