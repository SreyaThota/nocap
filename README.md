# NoCap

*Invoices. No cap.*

> 🚧 In development. There is no website yet, only a check you can run in the terminal.

NoCap helps small German businesses and freelancers understand the e-invoices they receive (XRechnung and ZUGFeRD): upload a file, see whether it passes the official rules, and get every problem explained in plain German or English.

**Checks against official rules. Not tax advice.**

## What works today

- `python -m nocap.result FILE` (run from backend/ with the project's own Python environment, see [docs/FIRST_RUN.md](docs/FIRST_RUN.md); another Python can crash) checks one XRechnung (UBL or CII) or ZUGFeRD PDF with the official KoSIT validator (running in Docker) and prints the full result. KoSIT alone decides valid or invalid. [docs/DEMO.md](docs/DEMO.md) shows three real runs.
- Plain-language explanations of each error (German and English) are built and tested, but only against a fake model: no real Claude API call has been made yet. Without a key, every error is shown with the validator's own message, and the check still finishes.
- Not built yet: the web app, accounts, uploads in the browser, export.

How the AI part works and what is still unproven: [docs/AI.md](docs/AI.md). Evaluation: [docs/EVAL.md](docs/EVAL.md). Dev log: [docs/DEVLOG.md](docs/DEVLOG.md).

The full README, with why I started, a live demo and results, comes once there is something real to show.

## Setup

```bash
git config core.hooksPath .githooks
```

## License

MIT © Sreya Thota
