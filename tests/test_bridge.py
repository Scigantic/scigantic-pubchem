import re
import threading

import pytest

import scigantic_pubchem as pubchem
import scigantic_pubchem.bridge as _bridge_module


@pytest.mark.needs_aws
def test_chembl_context_for_aspirin():
    ctx = pubchem.chembl_context(2244)
    assert ctx is not None
    assert ctx["chembl_id"] == "CHEMBL25"
    assert ctx["pref_name"] == "ASPIRIN"
    assert ctx["max_phase"] == 4


def test_chembl_context_no_xref_returns_none():
    ctx = pubchem.chembl_context(999999999)
    assert ctx is None


def test_bindingdb_measurements_returns_dataframe():
    df = pubchem.bindingdb_measurements(2244)
    assert "reactant_set_id" in df.columns


@pytest.mark.needs_aws
def test_base_connection_is_reused_not_rebuilt_per_call():
    _bridge_module._base_con = None  # force a fresh base connection
    pubchem.chembl_context(2244)
    first = _bridge_module._base_con
    assert first is not None
    pubchem.bindingdb_measurements(2244)
    assert _bridge_module._base_con is first  # same base connection, not rebuilt


@pytest.mark.needs_aws
def test_concurrent_calls_return_correct_distinct_results():
    # Guards against a real bug, not a hypothetical one: a single shared
    # DuckDB Connection is not safe for concurrent execute()/fetchone()
    # calls from multiple threads. Verified directly against this exact
    # scenario (two threads racing execute()/fetchone() on one connection)
    # before this fix: some calls silently returned None instead of the
    # real row, not an exception, a corrupted result. _get_connection()
    # hands out a fresh cursor() per call specifically to avoid this.
    cids = [2244, 2519, 1983]
    sequential = {cid: pubchem.chembl_context(cid) for cid in cids}

    results = {}
    lock = threading.Lock()

    def worker(cid):
        ctx = pubchem.chembl_context(cid)
        with lock:
            results[cid] = ctx

    threads = [threading.Thread(target=worker, args=(cid,)) for cid in cids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results == sequential


def _skip_if_surechembl_is_down(exc):
    # An outage at EBI says nothing about this package; any other error still fails.
    if re.match(r"SureChEMBL 5\d\d ", str(exc)):
        pytest.skip(f"SureChEMBL is down: {exc}")
    raise exc


def test_surechembl_patents_for_aspirin():
    surechembl = pytest.importorskip("scigantic_surechembl")
    try:
        _check_surechembl_patents_for_aspirin()
    except surechembl._client.SureChEMBLError as exc:
        _skip_if_surechembl_is_down(exc)


def _check_surechembl_patents_for_aspirin():
    ids = pubchem.surechembl_ids(2244)
    assert 1353 in ids
    hits = pubchem.surechembl_patents(2244, max_results=5)
    assert len(hits) == 5
    assert all(h.doc_id and h.url.startswith("https://www.surechembl.org/patent/") for h in hits)
    assert pubchem.surechembl_patents(999999999) == []
