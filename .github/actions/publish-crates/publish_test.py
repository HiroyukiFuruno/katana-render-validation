"""Compatibility entry point for the split publication test modules."""
from __future__ import annotations

if __name__ == "__main__":
    import unittest
    from publication_command_test import PublicationCommandTest
    from publication_owner_test import PublicationOwnerTest
    from publication_registry_test import PublicationRegistryTest
    from publication_workspace_test import PublicationWorkspaceTest

    unittest.main()
