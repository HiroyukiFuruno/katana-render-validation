"""Compatibility facade for the reference-cache CLI and Python imports."""
from cache_types import *
from cache_validation import *
from cache_entry import *
from cache_retention import *
from cache_materialize import *
from cache_publish import *
from cache_operations import *
from cache_owner import main

if __name__ == "__main__":
    raise SystemExit(main())
