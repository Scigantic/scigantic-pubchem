"""Query PubChem live via PUG REST, with caching and rate-limit-aware
retry PubChemPy doesn't have, plus live cross-references into
scigantic-chembl and scigantic-bindingdb. Also reads
s3://scigantic-pubchem, a weekly-refreshed local parquet mirror of
PubChem's compound identifier/name/mass registry, for CID-keyed bulk/
offline work (see the mirror module) -- everything else here is still a
live PUG REST call, no other mirror or download."""

from importlib.metadata import PackageNotFoundError, version as _version

from .bioassay import (
    aids_for_compound,
    aids_for_target,
    assay_cids,
    assay_results,
    assay_sids,
    assay_summary,
    compound_assay_results,
    compound_assay_results_many,
    dose_response,
    download_assay_results,
    download_dose_response,
)
from .auth import MissingCredentialsError
from .bridge import bindingdb_measurements, chembl_context, surechembl_ids, surechembl_patents
from .cache import cache_dir, disable_cache, enable_cache, is_cache_enabled
from .cache import clear as clear_cache
from .gene_protein import (
    gene_assay_results,
    gene_info,
    protein_assay_results,
    protein_info,
)
from .mirror import download as download_mirror
from .mirror import identifiers, inchi_keys, parent, substance_ids, synonyms
from .models import (
    AssayResult,
    AssaySummary,
    Compound,
    DoseResponsePoint,
    GeneInfo,
    ProteinInfo,
    RawAssayResult,
)
from .resolve import resolve, resolve_many
from .similarity import similar_compounds, similar_compounds_many, substructure_search
from .tox21 import TOX21_ENDPOINTS, tox21_matrix, tox21_results
from .xrefs import (
    chembl_id,
    chembl_ids_many,
    pdb_structures,
    pdb_structures_many,
    xrefs,
    xrefs_many,
)

try:
    __version__ = _version("scigantic-pubchem")
except PackageNotFoundError:
    # Running from a source checkout with no install (editable or not).
    __version__ = "0.0.0"

__all__ = [
    "resolve",
    "resolve_many",
    "similar_compounds",
    "similar_compounds_many",
    "substructure_search",
    "xrefs",
    "xrefs_many",
    "chembl_id",
    "chembl_ids_many",
    "pdb_structures",
    "pdb_structures_many",
    "chembl_context",
    "bindingdb_measurements",
    "surechembl_ids",
    "surechembl_patents",
    "assay_summary",
    "assay_results",
    "assay_cids",
    "assay_sids",
    "compound_assay_results",
    "compound_assay_results_many",
    "aids_for_compound",
    "aids_for_target",
    "download_assay_results",
    "dose_response",
    "download_dose_response",
    "gene_info",
    "protein_info",
    "gene_assay_results",
    "protein_assay_results",
    "TOX21_ENDPOINTS",
    "tox21_results",
    "tox21_matrix",
    "Compound",
    "AssaySummary",
    "AssayResult",
    "DoseResponsePoint",
    "RawAssayResult",
    "GeneInfo",
    "ProteinInfo",
    "enable_cache",
    "disable_cache",
    "is_cache_enabled",
    "cache_dir",
    "clear_cache",
    "identifiers",
    "inchi_keys",
    "synonyms",
    "parent",
    "substance_ids",
    "download_mirror",
    "MissingCredentialsError",
]
