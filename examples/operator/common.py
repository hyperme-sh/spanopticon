"""Utilities for the Cedar TEST network; no Fyber operator dependency."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ISSUER = "https://cedar.test/identity"
AUDIENCE = "cedar-operator"


def config():
    return json.loads(Path(os.environ["OPERATOR_CONFIG_FILE"]).read_text())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


@contextmanager
def transaction():
    with psycopg.connect(os.environ["OPERATOR_DATABASE_URL"], connect_timeout=5, row_factory=dict_row) as db:
        yield db
