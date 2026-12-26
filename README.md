# AI Project Troubleshooter
A public web app that assesses a troubled project and produces a recovery pack: a health dashboard, a risk register, a six-week recovery plan, stakeholder updates, a decision memo and a RACI matrix. It shows my project and delivery judgment, and how I work with AI tools.

**[Try the app](https://ai-troubleshooter-develop.streamlit.app/)**: pick a sample and click Analyze. No sign-up or key is needed. If the app has been asleep, it takes a minute to wake up. This is the only address where I run the app, so don't enter an API key anywhere else.

![A sample report: my notes on what I changed, above the AI draft and my final version side by side](docs/images/example-report.png)

## What you can do in version 0.1
- Open one of five sample projects in trouble, such as a billing cutover that caused customer outages or a card launch stuck on a vendor's delays. One sample is a healthy project, to show the short "looks healthy" result.
- See the AI's draft next to my corrected final version, with a short note on what I changed and why.
- Edit the risk register and the RACI, or override a health rating. The overall rating recalculates, and every change is marked as human-adjusted.
- Copy a stakeholder update, or download the report as Markdown or as HTML ready to print.

Each sample is a real recorded AI run, which I then reviewed and corrected. Live mode, where you analyze your own project with your own Claude API key, comes next (see the [roadmap](ROADMAP.md)).

## How this project is managed
This project is run with the same delivery methods the app teaches, and the records are public:

- **Plan:** the [spec](SPEC.md) sets the requirements and the [roadmap](ROADMAP.md) sets the milestones.
- **Tracking:** a public [GitHub Project board](https://github.com/users/io-sar/projects/5) shows the work, the risks and the decisions. Each milestone is broken into issues.
- **Risks:** each one is an issue with the same fields as the app's risk register: likelihood, impact, owner, mitigation and escalation level.
- **Decisions:** each one is an issue, and the ones that shape the architecture also get an ADR.
- **Reviews:** each milestone ends with a status update and a short retrospective.

The code is built with AI coding tools, and the delivery judgment is mine. This RACI shows the split:

| Activity | Author | Claude |
|---|---|---|
| Scope, priorities and decisions | A, R | C |
| Code and tests | A | R |
| Sample scenario text | A | R |
| Corrections to sample reports and "What I changed" notes | A, R | |
| Review of Greek UI text | A, R | |
| Status updates and retrospectives | A, R | C |

R is responsible, A is accountable, C is consulted.

## How it works
The app is a small Python monolith on [Streamlit](https://streamlit.io), split into modules with one-way dependencies. The rules are checked in CI with import-linter.

```mermaid
flowchart LR
    pages["Pages<br>app_pages/"] --> ui["UI and report state<br>ui/"]
    ui --> engines["Engines<br>engines/"]
    ui --> export["Export<br>export/"]
    ui --> i18n["Translations<br>i18n/"]
    engines --> llm["Claude client<br>llm/"]
    engines --> domain["Report schema and scoring<br>domain/"]
    export --> domain
    export --> i18n
    ui --> domain
```

**Data flow for a sample**
1. You pick a sample. The sample engine loads its recorded files: the scenario, the AI's diagnosis, its draft report and my final version.
2. Each file is checked against the report schema (Pydantic) as it loads, so the rest of the app can trust it.
3. The report lives only in your browser session. Your edits go through one state module, which marks them as human-adjusted and recalculates the scores.
4. The export turns the same report into Markdown or HTML, with every value escaped.

No network call is made and nothing is stored on a server.

**How the samples were made.** A local script ran each scenario through the two-stage Claude pipeline: first a diagnosis, then the full report. A third prompt repairs an answer that doesn't fit the schema. The prompts are versioned files in [`src/troubleshooter/prompts`](src/troubleshooter/prompts), and each sample records the model and prompt versions it was made with.

## Where to look
- [Architecture decisions (ADRs)](docs/adr): scoring, architecture style, the human edit markers, the choice of Claude.
- [Threat model](docs/threat-model.md): how visitor keys and input are protected, and the risks accepted.
- [Prompts](src/troubleshooter/prompts) and [samples](src/troubleshooter/samples).
- [Tests](tests): unit tests for scoring and the RACI rule, sample checks, export snapshots, security tests and UI tests.
- [CI workflow](.github/workflows/ci.yml): lint, strict type checks, import rules, tests and a secret scan on every push and pull request.

## Run it locally
You need [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync
uv run streamlit run streamlit_app.py
```

Run the checks:

```sh
uv run pytest -q
uv run ruff check
uv run mypy
uv run lint-imports
```

The demo needs no API key.

## Licence
[MIT](LICENSE)
