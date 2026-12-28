# Contributing

Thanks for considering a contribution. This is a single-maintainer, personal
knowledge base project — `CLAUDE.md` / `AGENTS.md` already document the
architecture traps that cost real time before, so read those first.

## Before you start

- Read `CLAUDE.md` (or `AGENTS.md`, identical content) for the real shape of
  the codebase and known gotchas.
- `docs/superpowers/OPEN-FINDINGS.md` lists open architectural decisions and
  deliberately-unfinished pieces — check it so you don't re-discover or
  re-litigate something already written down.
- `docs/PIPELINES.md` documents every scheduled job and ingestion path, in
  case your change touches one.
- For anything bigger than a small fix, open an issue first to agree on the
  approach before writing code.

## Development setup

```bash
cp .env.example .env   # set OPENAI_API_KEY
docker-compose up -d
```

See the README's Quick Start for details.

## Tests

```bash
docker-compose exec api scripts/run_tests.sh unit    # no database needed
docker-compose exec api scripts/run_tests.sh all     # full suite
npm --prefix frontend test
```

Add or update tests for any behavior change.

## Submitting a change

1. Fork the repo and create a branch off `main`.
2. Keep the change focused — one logical change per pull request.
3. Make sure `run_tests.sh` and the frontend tests pass.
4. Open a pull request describing what changed and why.

## License

By contributing, you agree that your contributions will be licensed under
the project's [AGPL-3.0 license](LICENSE).
