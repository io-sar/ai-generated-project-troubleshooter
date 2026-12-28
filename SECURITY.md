# Security policy

AI Project Troubleshooter is a personal portfolio project, maintained by one person on a best-effort basis. Security reports are welcome and taken seriously.

## Reporting a vulnerability

Please report privately, not in a public issue:

1. Open the repo's [Security tab](https://github.com/io-sar/ai-generated-project-troubleshooter/security).
2. Click **Report a vulnerability** and describe the problem, the steps to reproduce it and what an attacker could gain.

Please don't include a real API key in the report. You can expect a first reply within about a week. Once a fix is out, the report can be published with credit to you, if you'd like that.

## The official app

The author runs the app only at [ai-troubleshooter-develop.streamlit.app](https://ai-troubleshooter-develop.streamlit.app/). The code is public, so anyone can deploy a copy. Never enter an API key in a copy you don't run yourself. If you find a look-alike copy that asks for keys, please report it as above.

## What is in scope

- The deployed app and the code in this repo.
- Most of all, anything that could expose a visitor's API key, scenario or report: to logs, to disk, to another visitor's session, or to anyone other than the chosen model provider.
- Script injection through scenario text or model output, on the page or in the exported HTML report.
- Prompt injection that makes the app do something beyond writing a report, such as sending data elsewhere.

Out of scope: the model giving poor or wrong advice, the security of the model providers or of Streamlit Community Cloud, and denial of service against the free hosting.

The [threat model](docs/threat-model.md) lists the threats considered and how each is handled.

## Supported versions

Only the latest release and the version deployed from this repo get fixes.

## If a key leaks

**Who holds which key**

| Key | Owner | Where it is set |
|---|---|---|
| A visitor's API key | The visitor | Typed into the app for one browser session. Kept only in that session's memory, never stored or logged. |
| The author's Anthropic API key | The author | Only on the author's computer, in a gitignored local secrets file, for recording samples and running evals. The deployed app and CI never have it. |
| CI token | GitHub | The built-in `GITHUB_TOKEN`, read-only, issued fresh for each run. CI needs no other secret. |

**Steps for the author**, if the author's key is committed, logged or shown anywhere:

1. **Revoke** the key in the Anthropic console at once. Deleting the commit is not enough, because the repo is public and may already be copied.
2. **Replace** it with a new key, in the local secrets file only.
3. **Check usage** in the console for calls you didn't make, and confirm the monthly spending limit is still set.
4. **Find the cause** and add a test or check that would have caught it, such as a gitleaks rule.
5. **Record** what happened, when and what was done, in a risk issue on the [project board](https://github.com/users/io-sar/projects/5). Never include the key itself.

**If you're a visitor** and think your key was exposed through this app, revoke it with your provider, create a new one, and please report how it happened using the steps above.
