import os

import django
import pytest
from django.test.utils import setup_databases, setup_test_environment, teardown_databases, teardown_test_environment

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "campusvault.settings")
django.setup()


@pytest.fixture(scope="session", autouse=True)
def django_test_db():
    setup_test_environment()
    old_config = setup_databases(verbosity=1, interactive=False)
    try:
        yield
    finally:
        teardown_databases(old_config, verbosity=1)
        teardown_test_environment()
