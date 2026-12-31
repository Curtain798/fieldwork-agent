# Reproduction notes

## Choosing the source

A question about a trial has an account, timestamps and a cutoff. A question about the number 150 on a page has a cell, header and scale. Using the wrong representation loses important information.

| Question | Evidence to preserve | Method |
| --- | --- | --- |
| Did the account pay within a week? | Earliest trial, UTC times, event IDs, prior usage and later purchases | A temporary SQLite database and a bounded time join. [Event semantics](trials.md) |
| Did both groups improve? | Batch IDs and counts for both periods | Sum counts first. Reconcile contributions with rational arithmetic. [Funnel math](funnel.md) |
| What does 150 represent? | Page, row, column, raw text and currency scale | Resolve a validated [PDF Atlas](document.md) export. An optional original PDF verifies file identity. |

For a scanned report, a layout extraction tool such as [MinerU](https://github.com/opendatalab/MinerU) could recover the table. For a library of documents, [RAGFlow](https://github.com/infiniflow/ragflow) illustrates retrieval with citations. Here a single table cell is sufficient. A search hit containing 150 still needs the header to establish the unit. The app consumes PDF Atlas schema version 1. Other parsers would need an adapter that preserves these checks.

## Follow the evidence

1. [Route the question](../fieldwork/planner.py) to one dataset. Decline unsupported cross-source or predictive requests. A cause question can show descriptive evidence while leaving causation unverified.
2. [Run the analysis](../fieldwork/agent.py) using the selected input. The demo loads a fixed fixture. A supplied file has its own scope and never falls back to demo records. Failed validation stops the run.
3. When failures or refunds increase, [compare matched cells](diagnostics.md). Rank increases in rates, attach event IDs, flag sparse denominators and surface missing comparisons. This is a descriptive search. Looking across several cells can select an extreme result by chance.
4. Return a structured record with `status`, `sources`, `trace`, `data`, `findings` and `next`. The statuses are `observed`, `scenario`, `review` and `insufficient`. Check assumptions in `scenario.shares` for a mix experiment. [HTML](../fieldwork/report.py) and JSON use the same analysis contract.

See the [worked release memo](release-review.md) for a decision and an experiment that could change it. The app has no control over production releases.

## Rebuild the fixtures

The release log comes from [eight declared strata](../scripts/make_trials.py). Run `python scripts/make_trials.py` to regenerate `examples/trials.csv`. The generator writes to the example path. Keep local inputs elsewhere.

The other inputs are from [Fieldwork Analytics at 081d6df](https://github.com/Curtain798/fieldwork-analytics/tree/081d6df01c24fd4459b380f3782e76fcbd15f4c4). From a checkout of that revision with PDF Atlas installed per its README, use fresh output directories.

```sh
python funnel-audit/funnel_audit.py funnel-audit/examples/funnel.csv --baseline before --compare after --out run-funnel
python -m pdfatlas pdf-atlas/examples/quarterly-brief.pdf --out run-pdf --language en
```

The input CSV and PDF are copied byte-for-byte. The two `evidence.json` exports are stored under distinct names in [examples](../examples). To check them here, run the three file-based commands in the [README](../README.md#bring-a-file). Checking a digest alone cannot establish that extraction was accurate. Inspect the original page and reconcile the raw value and multiplier.

## Regression notebook

| Failure observed during development | Fix and executable check |
| --- | --- |
| The substring *version* in *conversion* sent an English funnel question to the trial tool. *Improve* also matched *prove*. | Use word boundaries for these terms and exercise all suggested questions in [both languages](../tests/test_agent.py). |
| An assumed 40% conversion rate was silently interpreted as a 40% traffic share. A single-letter group could match the middle of a word. | Require mix language, an explicit target and exact label matching. [Scenario cases](../tests/test_scenarios.py) |
| The scenario answered 51.67% while the slider still showed the observed 21%. | Initialize the slider from the returned weights. Dragging previews another split without changing the submitted record. |
| A question about 150 million USD matched a raw 150 under a thousands header. | Require the stated unit and scale to agree with the normalized amount. [Document cases](../tests/test_document_intent.py) |
| No uses or payers produced a quality comparison with two empty rates. | Withhold unavailable comparisons and retain valid checks. [Missing denominator cases](../tests/test_drilldown.py) |

## Optional intent routing

To try additional phrasing, start a local Ollama service with an installed local model. Replace `MODEL_NAME` with its name and use `python -m fieldwork serve --open --model MODEL_NAME` or append `--model MODEL_NAME` to an `ask` command. Choose a local model and check your Ollama configuration before asking private questions.

The optional [chat request](https://docs.ollama.com/api/chat) goes to `127.0.0.1:11434` and requests a [structured output](https://docs.ollama.com/capabilities/structured-outputs). The request includes the user's question, allowed intent names and descriptions. Uploaded files and calculation results stay out of the prompt. The model cannot return SQL or answer text. Malformed responses and unavailable services fall back to rules. The automated suite uses a simulated transport. It measures routing constraints, not the accuracy of a particular model.

## Local checks

```sh
python -B -S -m fieldwork check
python -B -S -m unittest discover -s tests -v
```

The first command checks twelve end-to-end expectations. The second exercises validation, analysis, scenario handling, reporting, the optional routing contract and the local HTTP service. These are deterministic examples. They do not estimate performance on unrestricted business questions.
