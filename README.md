# petstore-api-tests

API tests for the Swagger Petstore v2 API. Python, pytest, Schemathesis and Allure, run in Jenkins.

- Plan and roadmap: https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB
- Conventions for people and agents: [CLAUDE.md](CLAUDE.md)

## Quick start
```bash
make install   # uv sync + pre-commit hooks
make verify    # lint, type check, framework unit tests
```
Running the suites against the system under test (`make up`, `make smoke`) needs Docker and arrives in M1.
