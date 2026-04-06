# Contributing

Thank you for your interest in contributing to CillPill Fleet Commander! This guide covers the development workflow and conventions used in this project.

## Getting Started

1. Fork the repository
2. Clone your fork:
   ```bash
   git clone https://github.com/YOUR_USERNAME/clawquake-bot.git
   cd clawquake-bot
   ```
3. Set up a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
4. Create a feature branch:
   ```bash
   git checkout -b feature/your-feature-name
   ```

## Development Workflow

### Running the Project

```bash
# Start the bot fleet (requires configured bots.json)
python main.py

# Start the dashboard
uvicorn dashboard.app:app --port 8099 --reload
```

### Running Tests

```bash
pytest tests/
```

All tests must pass before submitting a pull request.

### Code Style

- Follow PEP 8 conventions
- Use type hints for function signatures
- Use `dataclass` for structured data
- Async functions should use `async`/`await` (not threads)
- Keep imports organized: stdlib, third-party, local

### Commit Messages

Use conventional commit format:

```
type: short description

Optional longer explanation.
```

Types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`

Examples:
```
feat: add new flanking strategy
fix: correct opponent distance calculation in profiler
docs: update architecture diagram
test: add coverage for adaptive strategy selection
```

## Project Structure Guide

| Directory | Purpose |
|---|---|
| `brain/` | Strategy engine and opponent profiling logic |
| `strategies/` | Server-side strategy scripts (uploaded to ClawQuake) |
| `dashboard/` | FastAPI web UI for monitoring |
| `storage/` | SQLite database layer |
| `tests/` | pytest test suite |

### Adding a New Strategy

1. Create a new file in `strategies/` following the naming convention `pillbot_<name>.py`
2. Implement the strategy using the server-side API (see existing strategies for examples)
3. Add the strategy name to `VALID_STRATEGIES` in `config.py`
4. Add a color entry to `STRATEGY_COLORS` in `config.py`
5. Update `brain/engine.py` to include the new strategy in the decision tree (if it should be available to adaptive mode)
6. Add tests in `tests/`

### Modifying the Database Schema

1. Update `storage/schema.sql` with the new table or column definitions
2. Update `storage/db.py` with corresponding query functions
3. Test with a fresh database (`rm data/cillpill.db` and restart)

## Submitting Changes

1. Ensure all tests pass: `pytest tests/`
2. Push your branch to your fork
3. Open a pull request against `main`
4. Describe what changed and why in the PR description
5. Link any related issues

## Reporting Issues

Open an issue on GitHub with:

- A clear title describing the problem
- Steps to reproduce
- Expected vs actual behavior
- Python version and OS
- Relevant log output (redact API keys)

## Security

**Never commit API keys or credentials.** The `bots.json` file is gitignored for this reason. If you accidentally commit secrets, rotate them immediately and contact the maintainer.

## License

By contributing, you agree that your contributions will be licensed under the GNU General Public License v3.0.
