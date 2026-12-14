# Talent Market Scout Agent

A customer success manager can turn a role and location into a brief on observed demand, advertised pay, and skills. The agent keeps the postings behind each finding.

## Environment

Use CPython 3.12. The tested patch release is listed in `.python-version`. Create an isolated environment before installing the locked packages.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip check
cp .env.example .env
```

On Windows, activate with `.venv\Scripts\activate`. Fill the private `.env` with an Adzuna application ID and key and an OpenAI-compatible model key for live searches.

`requirements.in` explains the direct dependencies. `requirements.txt` pins direct and transitive versions with hashes and platform markers. Keep the application in its own environment to avoid conflicts with other projects.
