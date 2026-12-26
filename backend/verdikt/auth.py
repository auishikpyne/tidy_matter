"""Who is calling? Checked on every request, with no exceptions.

Supabase signs each login token with its private key. We check the
signature with Supabase's public key (published at the JWKS address), plus
the expiry, issuer and audience. Anything wrong means 401: not signed in.
"""
from dataclasses import dataclass

import jwt
from fastapi import HTTPException, Request

from verdikt.config import settings

# Only public-key algorithms. Refusing "HS256" and "none" blocks the classic
# trick of forging a token by switching the algorithm in its header.
ALLOWED_ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"

_jwks_client: jwt.PyJWKClient | None = None


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str | None
    claims: dict


def _unauthorized(detail: str = "Not signed in, or your session has expired. Please sign in again.") -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _keys() -> jwt.PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(settings().jwks_url, cache_keys=True, lifespan=600)
    return _jwks_client


def verify_token(token: str) -> CurrentUser:
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in ALLOWED_ALGORITHMS:
            raise _unauthorized()
        signing_key = _keys().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=ALLOWED_ALGORITHMS,
            audience=AUDIENCE,
            issuer=settings().token_issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except jwt.PyJWKClientConnectionError:
        # We cannot check the token, so we do not let anyone in.
        raise HTTPException(status_code=503, detail="Sign-in service unavailable. Please try again shortly.")
    except jwt.PyJWTError:
        raise _unauthorized()

    if claims.get("role") != "authenticated":
        raise _unauthorized()
    return CurrentUser(id=claims["sub"], email=claims.get("email"), claims=claims)


def current_user(request: Request) -> CurrentUser:
    """FastAPI dependency: add `user: CurrentUser = Depends(current_user)` to an endpoint."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized()
    return verify_token(token.strip())
