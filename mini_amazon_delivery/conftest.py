"""pytest setup: keeps tests away from the real delivery.db.

This file also sits in the project root, which makes pytest add the root folder
to sys.path so the tests can `import service`, `import app`, and so on.
"""
import os
import tempfile

# `import app` creates a module-level app that opens DELIVERY_DB. Point it at a throw-away file.
os.environ["DELIVERY_DB"] = os.path.join(tempfile.mkdtemp(prefix="delivery_tests_"), "default.db")
