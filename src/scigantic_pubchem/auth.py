"""Signed access to the mirror.

s3://scigantic-pubchem and s3://scigantic-chembl are Requester Pays buckets: S3
refuses anonymous requests, and whoever makes a request pays for its data
transfer (nothing for a read from inside the buckets' own region). Reads of
either go through here, using whatever AWS credentials the machine already has.
The live PUG REST calls and scigantic-bindingdb need none of this.
"""

from __future__ import annotations

import threading
from typing import Any

from botocore.credentials import Credentials
from botocore.session import Session

REGION = "us-east-1"
MIRROR_BUCKET = "scigantic-pubchem"
CHEMBL_BUCKET = "scigantic-chembl"

_lock = threading.Lock()
_credentials: Credentials | None = None
_client: Any = None


class MissingCredentialsError(RuntimeError):
    """Raised when no AWS credentials are configured."""


def _resolve_credentials() -> Credentials:
    # Kept for the life of the process: botocore refreshes temporary
    # credentials (an IAM role, SSO) on this object as they expire, so callers
    # must ask it for a frozen copy each time rather than hold on to one.
    global _credentials
    with _lock:
        if _credentials is None:
            _credentials = Session().get_credentials()
        if _credentials is None:
            raise MissingCredentialsError(
                "This mirror is a Requester Pays bucket, so reading it needs "
                "AWS credentials; the account they belong to pays any data transfer. "
                "Run `aws configure`, or set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY. "
                "Reads from inside us-east-1 have no transfer charge."
            )
        return _credentials


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def secret_sql() -> str:
    """DuckDB statement registering the caller's credentials for the mirror."""
    frozen = _resolve_credentials().get_frozen_credentials()
    token = f", SESSION_TOKEN {_quote(frozen.token)}" if frozen.token else ""
    return (
        "CREATE OR REPLACE SECRET requester_pays (TYPE s3, PROVIDER config, "
        f"KEY_ID {_quote(frozen.access_key)}, SECRET {_quote(frozen.secret_key)}{token}, "
        f"REGION '{REGION}', REQUESTER_PAYS true, SCOPE ('s3://{MIRROR_BUCKET}', 's3://{CHEMBL_BUCKET}'))"
    )


def s3_client() -> Any:
    """A shared S3 client (botocore clients are safe to use across threads)."""
    global _client
    _resolve_credentials()
    with _lock:
        if _client is None:
            _client = Session().create_client("s3", region_name=REGION)
        return _client
