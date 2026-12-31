# Fieldwork Agent

[简体中文](README.zh-CN.md) · [Read the release review](docs/release-review.md) · [Data and methods](docs/methods.md) · [Run checks](https://github.com/Curtain798/fieldwork-agent/actions/workflows/verify.yml)

**Trial conversion fell five points. Should we roll back?** Fieldwork investigates that question on your computer. It checks who entered the trial, splits the change by customer group, then follows a rise in failures or refunds back to individual events.

![Synthetic case. Conversion falls from 37% to 32%. Improvements within groups add seven points and a change in customer mix subtracts twelve. Failures rise from two to seven per hundred uses.](docs/release.svg)

In this example, all four groups improved. Direct sign-ups held steady at 60 per version, but far fewer had tried the free plan. Reliability deserves a separate investigation. Among direct sign-ups new to the product, failed requests rose from **1/40 to 7/80**. Inspect [E0315](examples/trials.csv#L316) and [E0547](examples/trials.csv#L548) before expanding the rollout. The records alone cannot establish a version effect.

## Run in a minute

Use Python 3.10+ with SQLite. The default workflow runs offline with the standard library. No account, API key or package installation is needed.

```sh
git clone https://github.com/Curtain798/fieldwork-agent.git
cd fieldwork-agent
python -m fieldwork serve --open
```

On Windows, you can also extract the [source ZIP](https://github.com/Curtain798/fieldwork-agent/archive/refs/heads/main.zip) and double-click `start-windows.cmd`. Use `python3` where needed. Select **English** in the upper right. Open **Evidence** to inspect counts and source IDs, or the investigation log to see which checks ran. Stop with Ctrl+C.

## Three questions you can try

| Ask | What the agent checks |
| --- | --- |
| [Should we roll back?](docs/trials.md) | Deduplicated first trials with seven full days of follow-up, prior usage, channel mix, [quality signals](docs/diagnostics.md) and missing denominators. |
| [What if we held the original mix?](docs/funnel.md) | Conversion fell from 45% to 21%. With the old shares and later rates, the hypothetical result is 51.67%. Move the slider to explore other shares. |
| [What does 150 mean in the report?](docs/document.md) | The [page 1 header](examples/quarterly-brief.pdf) says USD thousands. Row 3, column 2 represents **150,000 USD**. The author's explanation is a separate claim. |

The three examples use distinct synthetic populations. Ask *Did marketing cause the drop in returning visitors?* and the agent identifies the missing exposure and control records. It also declines to use a quarterly PDF to explain an unrelated experiment.

```sh
python -m fieldwork ask "Should we roll back?" --format html --out review.html
python -m fieldwork ask "What if returning share were 40%?" --format json
python -m fieldwork ask "What does 150 mean in the report?"
python -m fieldwork ask "Did marketing cause the drop in returning visitors?"
```

## Bring a file

Select a workspace and choose **Import data**, or specify `--case` and `--input` on the command line. Replace the paths and cutoff below. Each file is limited to 4 MB. Use UTF-8 for CSV and JSON.

```sh
python -m fieldwork ask "How did failures and refunds change?" --case trials --input examples/trials.csv --as-of 2026-06-01T00:00:00Z
python -m fieldwork ask "How much did conversion change?" --case funnel --input examples/funnel.csv --baseline before --compare after --audit examples/funnel.evidence.json
python -m fieldwork ask "What was Q2 revenue?" --case document --input examples/quarterly.evidence.json --pdf examples/quarterly-brief.pdf
```

- **Trials** require an exclusive UTC cutoff. Version labels sort lexically. Use ordered names such as `v01`, `v02`. Supply the history before the first trial, too.
- **Funnel** needs disjoint visitor counts. An optional [Funnel Audit](https://github.com/Curtain798/fieldwork-analytics/tree/main/funnel-audit) export enables an independent reconciliation.
- **Documents** use [PDF Atlas](https://github.com/Curtain798/fieldwork-analytics/tree/main/pdf-atlas) evidence JSON. Use `--pdf` in the CLI to verify the original file digest. PDF parsing happens upstream.

The browser talks to a loopback server. Inputs and recent questions stay in memory for the current session. Reload to clear the workspace. Review downloaded reports before sharing because they can contain source excerpts, event IDs and your question.

## How it works

The [planner](fieldwork/planner.py) routes Chinese or English questions to a bounded set of tools. The [agent](fieldwork/agent.py) checks source compatibility, calculates results and conditionally requests more detail. SQLite builds trial cohorts. Python reconciles counts, rates and document units. JSON carries the inputs' digests, observations, checks, scenario assumptions and execution trace.

By default the planner uses rules. An [optional local Ollama model](docs/methods.md#optional-intent-routing) can select an intent. Calculations always run in code. Unfamiliar phrasing can be misclassified. Inspect the selected scope and denominators before acting.

```sh
python -m fieldwork check
python -m unittest discover -s tests -v
```

See [reproduction notes and regression cases](docs/methods.md) and the [example data attribution](NOTICE.md).
