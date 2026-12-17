"""Compatibility module; tests are split by responsibility."""

from reference_cache_materialize_test import ReferenceCacheMaterializeTests
from reference_cache_owner_test import ReferenceCacheOwnerTests
from reference_cache_process_test import ReferenceCacheProcessTests

__all__ = [
    "ReferenceCacheMaterializeTests",
    "ReferenceCacheOwnerTests",
    "ReferenceCacheProcessTests",
]
