from __future__ import annotations

import os
import shutil
import tempfile
from unittest import TestCase

ENV_NAME = "CODEAGENT_DB_PATH"


def _reset_singletons() -> None:
    from mis_agentes_inteligentes.runtime import event_bus
    from mis_agentes_inteligentes.storage import database

    database._global_db_manager = None
    event_bus._global_event_bus = None


def isolate_test_database(case: TestCase) -> str:
    temp_dir = tempfile.mkdtemp(prefix="codeagent-test-db-")
    db_path = os.path.join(temp_dir, "codeagent_test.db")
    previous = os.environ.get(ENV_NAME)

    os.environ[ENV_NAME] = db_path
    _reset_singletons()

    def cleanup() -> None:
        if previous is None:
            os.environ.pop(ENV_NAME, None)
        else:
            os.environ[ENV_NAME] = previous
        _reset_singletons()
        shutil.rmtree(temp_dir, ignore_errors=True)

    case.addCleanup(cleanup)
    return db_path
