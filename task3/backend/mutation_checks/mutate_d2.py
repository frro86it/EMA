"""Mutation check Fase D (2): la RIMOZIONE della guardia di autenticazione dalle rotte riservate di Applications deve essere vista
dall'inventario delle rotte e dai test di autenticazione, non solo da test che dipendono da un'identità finta.
Si eseguono SOLO test_route_inventory.py e i test di autenticazione di test_applications_api.py."""
from runner import run_group

TESTS = ["tests/test_route_inventory.py", "tests/test_applications_api.py::test_company_endpoints_require_a_valid_access_token"]
RTR = "app/modules/applications/router.py"
M = [
 ("router: il download non richiede autenticazione", RTR,
  "    def download_cv(application_id: str, company: AuthenticatedCompany = Depends(require_company),\n                    service: ApplicationService = Depends(get_service)):\n        try:\n            application, stream = service.open_cv(company.company_id, application_id)",
  "    def download_cv(application_id: str,\n                    service: ApplicationService = Depends(get_service)):\n        try:\n            application, stream = service.open_cv('c-1', application_id)"),
 ("router: l'elenco delle candidature non richiede autenticazione", RTR,
  "    def list_for_job(job_id: str, limit: int = limit_q, offset: int = offset_q,\n                     company: AuthenticatedCompany = Depends(require_company),\n                     service: ApplicationService = Depends(get_service)):\n        try:\n            return [_out(a) for a in service.list_for_job(company.company_id, job_id, limit, offset)]",
  "    def list_for_job(job_id: str, limit: int = limit_q, offset: int = offset_q,\n                     service: ApplicationService = Depends(get_service)):\n        try:\n            return [_out(a) for a in service.list_for_job('c-1', job_id, limit, offset)]"),
 ("router: il dettaglio non richiede autenticazione", RTR,
  "    def detail(application_id: str, company: AuthenticatedCompany = Depends(require_company),\n               service: ApplicationService = Depends(get_service)):\n        try:\n            return _out(service.get(company.company_id, application_id))",
  "    def detail(application_id: str,\n               service: ApplicationService = Depends(get_service)):\n        try:\n            return _out(service.get('c-1', application_id))"),
]
if __name__ == "__main__":
    run_group("Fase D (guardie)", TESTS, M, out_name="d2")
