"""Tenant-scoped reference resource for the minimum profile."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi import Depends
import jwt
import psycopg


def connect():
    return psycopg.connect(os.environ["MINIMUM_DATABASE_URL"], connect_timeout=5)


@asynccontextmanager
async def lifespan(app):
    app.state.key = Path(os.environ["IDENTITY_PUBLIC_KEY_FILE"]).read_bytes()
    app.state.algorithm = os.environ["IDENTITY_ALGORITHM"]
    if app.state.algorithm not in ("EdDSA", "RS256"):
        raise ValueError("Unsupported issuer algorithm")
    app.state.issuer = os.environ["IDENTITY_ISSUER"]
    app.state.audience = os.environ["IDENTITY_AUDIENCE"]
    yield


app = FastAPI(title="Minimum tenant directory", version="1", lifespan=lifespan)


@app.get("/health/ready")
def ready():
    with connect() as db:
        db.execute("SELECT id FROM tenants LIMIT 1").fetchall()
    return {"ready": True}


@app.get("/v1/tenants/{tenant_id}")
def tenant(tenant_id: UUID, credential: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    try:
        claims = jwt.decode(credential.credentials, app.state.key, algorithms=[app.state.algorithm],
                            audience=app.state.audience, issuer=app.state.issuer,
                            options={"require": ["sub", "tenant_id", "exp", "iat"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid access token") from None
    if claims["tenant_id"] != str(tenant_id):
        raise HTTPException(403, "Tenant access denied")
    with connect() as db:
        row = db.execute("SELECT id FROM tenants WHERE id = %s", (str(tenant_id),)).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown tenant")
    return {"tenant_id": row[0]}
