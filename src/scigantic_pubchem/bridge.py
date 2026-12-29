"""Cross-reference a PubChem compound into scigantic-chembl and
scigantic-bindingdb. Both are live, on-demand DuckDB httpfs queries against
those mirrors, not a precomputed table shipped with this package.

Needs duckdb: `pip install "scigantic-pubchem[bridge]"`. Everything else in
this package works without it.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from .auth import CHEMBL_BUCKET as _CHEMBL_BUCKET
from .auth import secret_sql
from .xrefs import chembl_id as _chembl_id

if TYPE_CHECKING:
    import duckdb
    import pandas as pd

_BINDINGDB_BUCKET = "scigantic-bindingdb"

_base_con: "duckdb.DuckDBPyConnection | None" = None
_base_con_lock = threading.Lock()
_registered_secret: str | None = None


def _get_connection(signed: bool = True) -> "duckdb.DuckDBPyConnection":
    """A fresh cursor on a lazily-created, shared base connection.

    The old behavior opened a brand new duckdb.connect() on every call,
    re-running INSTALL/LOAD httpfs and re-creating the S3 secret every
    time. The real cost was discarding whatever DuckDB itself caches
    about a remote parquet file (footer, row group metadata) along with
    it, so looping this over many identifiers re-paid that S3 metadata
    fetch on every single call.

    A single DuckDB Connection is not safe for concurrent execute() calls
    from multiple threads. Verified directly, not assumed: two threads
    racing execute()/fetchone() on the same connection silently returned
    None for some of them instead of raising, corrupted results rather
    than a clean failure. cursor() is DuckDB's own way to get an
    independent, thread-safe handle that still shares the parent's loaded
    extensions, registered secrets, and caching (confirmed live against
    the real S3 mirror, concurrently, from multiple threads). So the base
    connection's setup and whatever it caches pays its cost once per
    process, while every call here still gets its own safe cursor, the
    same safety a caller looping this from a thread pool (the way
    xrefs_many()/resolve_many() already do internally) needs.

    signed=False skips the AWS credentials, for a query that only touches
    buckets open to anonymous reads.
    """
    global _base_con, _registered_secret
    # Resolved first, so a missing credential raises before any setup work.
    secret = secret_sql() if signed else None
    if _base_con is None:
        with _base_con_lock:
            if _base_con is None:
                try:
                    import duckdb
                except ImportError as exc:
                    raise ImportError(
                        "this needs duckdb. Install with: pip install 'scigantic-pubchem[bridge]'"
                    ) from exc
                con = duckdb.connect()
                # Inside a Jupyter kernel without ipywidgets, DuckDB (1.5.5) raises
                # InvalidInputException on ANY change to enable_progress_bar, even turning
                # it off ("required package 'ipywidgets' is missing"). Plain Python never
                # hits it; a notebook on an image without ipywidgets fails on the first
                # call. The setting is cosmetic; skip it rather than fail the connection.
                try:
                    con.execute("SET enable_progress_bar=false")
                except duckdb.Error:
                    pass
                con.execute("INSTALL httpfs")
                con.execute("LOAD httpfs")
                con.execute("SET s3_region='us-east-1'")
                # The default for buckets that allow anonymous reads
                # (scigantic-bindingdb); secret_sql()'s is scoped to the others.
                con.execute(
                    "CREATE OR REPLACE SECRET anon (TYPE s3, PROVIDER config, KEY_ID '', SECRET '')"
                )
                _base_con = con
                _registered_secret = None
    if secret is not None:
        # Temporary credentials rotate during a long session; re-register only
        # when they have.
        with _base_con_lock:
            if secret != _registered_secret:
                _base_con.cursor().execute(secret)
                _registered_secret = secret
    return _base_con.cursor()


def chembl_context(
    identifier: str | int,
    namespace: str = "cid",
    chembl_release: str = "chembl_37",
) -> dict[str, Any] | None:
    """ChEMBL context for a PubChem compound: resolves the ChEMBL ID via a
    live PubChem cross-reference (see xrefs.chembl_id), then looks up that
    compound's pref_name, max_phase and molregno in scigantic-chembl.

    Returns None if PubChem has no ChEMBL cross-reference for this
    identifier, or if that ChEMBL ID isn't in this mirror's release.
    """
    cid = _chembl_id(identifier, namespace=namespace)
    if cid is None:
        return None
    con = _get_connection()
    mol = f"s3://{_CHEMBL_BUCKET}/{chembl_release}/parquet/molecule_dictionary.parquet"
    row = con.execute(
        f"SELECT molregno, chembl_id, pref_name, max_phase FROM read_parquet('{mol}') "
        "WHERE chembl_id = ?",
        [cid],
    ).fetchone()
    if row is None:
        return {"chembl_id": cid, "molregno": None, "pref_name": None, "max_phase": None}
    return {"molregno": row[0], "chembl_id": row[1], "pref_name": row[2], "max_phase": row[3]}


def bindingdb_measurements(
    cid: int,
    bindingdb_release: str = "202608",
) -> "pd.DataFrame":
    """Binding measurements scigantic-bindingdb has for this PubChem CID.

    BindingDB's own measurements table already carries a pubchem_cid column,
    so this is a live filter against it, not a precomputed join, and it
    reflects the mirror as it stands with no separate build step.
    """
    con = _get_connection(signed=False)
    path = f"s3://{_BINDINGDB_BUCKET}/{bindingdb_release}/parquet/measurements.parquet"
    return con.execute(
        f"SELECT reactant_set_id, ligand_smiles, ki_nm_value, ic50_nm_value, "
        f"kd_nm_value, ec50_nm_value, curation_source "
        f"FROM read_parquet('{path}') WHERE pubchem_cid = ?",
        [cid],
    ).df()


def surechembl_ids(cid: int) -> list[int]:
    """The SureChEMBL compound ids UniChem maps this PubChem CID to, via
    scigantic-surechembl (a structure can sit under more than one
    SureChEMBL id; aspirin, CID 2244, is 1353 and 29350479)."""
    surechembl = _surechembl()
    return list(surechembl.surechembl_ids_for("pubchem", int(cid)))


def surechembl_patents(cid: int, max_results: int = 100) -> list[Any]:
    """Patents in which this PubChem compound was found, from SureChEMBL
    (EMBL-EBI's 31M compounds extracted from 45M patents), as
    scigantic_surechembl.PatentHit records (doc_id, title,
    publication_date, assignee, url). The union over every SureChEMBL id
    the CID maps to. Use scigantic-surechembl directly for the patent
    text, extracted chemistry and structure search; this is the pointer
    from a CID into that package.
    """
    surechembl = _surechembl()
    return list(surechembl.patents_for_pubchem_cid(int(cid), max_results=max_results))


def _surechembl() -> Any:
    try:
        import scigantic_surechembl
    except ImportError as exc:
        raise ImportError(
            "this needs scigantic-surechembl. Install with: pip install 'scigantic-pubchem[bridge]'"
        ) from exc
    return scigantic_surechembl
