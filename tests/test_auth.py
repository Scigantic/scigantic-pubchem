import io

import duckdb
import pytest
from botocore.credentials import Credentials
from botocore.stub import Stubber

from scigantic_pubchem import auth, bridge, download_mirror


@pytest.fixture(autouse=True)
def fresh_auth(monkeypatch):
    monkeypatch.setattr(auth, "_credentials", None)
    monkeypatch.setattr(auth, "_client", None)


def test_missing_credentials_error_says_what_to_do(monkeypatch):
    monkeypatch.setattr(auth.Session, "get_credentials", lambda self: None)
    with pytest.raises(auth.MissingCredentialsError, match="aws configure"):
        auth.secret_sql()
    with pytest.raises(auth.MissingCredentialsError, match="Requester Pays"):
        auth.s3_client()


def test_secret_is_accepted_by_duckdb_and_scoped_to_the_mirror(monkeypatch):
    # A quote in a credential must not break, or break out of, the statement.
    monkeypatch.setattr(auth, "_credentials", Credentials("AKIA'TEST", "se'cret", "to'ken"))
    con = duckdb.connect()
    con.execute(auth.secret_sql())
    [(scope, text)] = con.execute(
        "SELECT scope, secret_string FROM duckdb_secrets()"
    ).fetchall()
    assert scope == ["s3://scigantic-pubchem", "s3://scigantic-chembl"]
    assert "requester_pays=true" in text.lower()


def test_rotated_credentials_are_picked_up(monkeypatch):
    creds = Credentials("AKIAOLD", "s")
    monkeypatch.setattr(auth, "_credentials", creds)
    assert "AKIAOLD" in auth.secret_sql()
    creds.access_key = "AKIANEW"
    assert "AKIANEW" in auth.secret_sql()


def test_download_agrees_to_pay(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "_credentials", Credentials("AKIATEST", "s"))
    client = auth.s3_client()
    request = {
        "Bucket": "scigantic-pubchem",
        "Key": "parquet/parent.parquet",
        "RequestPayer": "requester",
    }
    with Stubber(client) as stub:
        stub.add_response("head_object", {"ContentLength": 4}, request)
        stub.add_response("get_object", {"Body": io.BytesIO(b"data")}, request)
        paths = download_mirror(str(tmp_path), tables=["parent"])
    assert (tmp_path / "parent.parquet").read_bytes() == b"data"
    assert paths == {"parent": str(tmp_path / "parent.parquet")}


def test_shared_connection_registers_rotated_credentials_once(monkeypatch):
    monkeypatch.setattr(bridge, "_base_con", None)
    monkeypatch.setattr(bridge, "_registered_secret", None)
    creds = Credentials("AKIAOLD", "s")
    monkeypatch.setattr(auth, "_credentials", creds)

    def key_id():
        con = bridge._get_connection()
        [(text,)] = con.execute(
            "SELECT secret_string FROM duckdb_secrets() WHERE name = 'requester_pays'"
        ).fetchall()
        return text

    assert "AKIAOLD" in key_id()
    creds.access_key = "AKIANEW"
    assert "AKIANEW" in key_id()


def test_unsigned_connection_needs_no_credentials(monkeypatch):
    monkeypatch.setattr(bridge, "_base_con", None)
    monkeypatch.setattr(auth.Session, "get_credentials", lambda self: None)
    con = bridge._get_connection(signed=False)
    assert con.execute("SELECT name FROM duckdb_secrets()").fetchall() == [("anon",)]
    with pytest.raises(auth.MissingCredentialsError):
        bridge._get_connection()
