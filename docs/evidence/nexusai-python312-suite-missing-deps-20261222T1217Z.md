# Python 3.12 suite environment check

`python3.12 --version` reported 3.12.13. `python3.12 -m unittest discover -s tests -v` ran 153 discovered tests and ended with 5 import errors because this interpreter has no installed FastAPI/Pydantic. No package was installed. The supported dependency-bearing Python 3.12 test environment is not available at this interpreter path; the full 162/162 result remains the separate Python 3.15.3 environment evidence, whose dependency versions also differ from repository pins.

Raw output: [`nexusai-python312-suite-missing-deps-20261222T1217Z.log`](nexusai-python312-suite-missing-deps-20261222T1217Z.log).
