"""Mutation check delle correzioni C1-C4 (Fase D). Uso: python mutation_checks/mutate_c.py"""
from runner import run_group
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

TESTS = ["tests/test_jobs_api.py", "tests/test_jobs_router.py", "tests/test_pagination.py"]
M = [
 ("C1: JobIn torna ad ignorare i campi estranei", "app/modules/jobs/schemas.py",
  '    model_config = ConfigDict(extra="forbid")\n\n', ""),
 ("C2: offset senza limite superiore", "app/core/pagination.py",
  "Query(0, ge=0, le=MAX_OFFSET)", "Query(0, ge=0)"),
 ("C2: limit senza tetto", "app/core/pagination.py",
  "Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)", "Query(DEFAULT_PAGE_SIZE, ge=1)"),
 ("C2: il tetto dell'offset è fuori di uno (ammette 10_001)", "app/core/pagination.py",
  "le=MAX_OFFSET", "le=MAX_OFFSET + 1"),
]
if __name__ == "__main__":
    run_group("C1-C4", TESTS, M, out_name="c")
