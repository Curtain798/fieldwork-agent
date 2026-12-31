# From a PDF cell to a checked amount

In the [sample PDF](../examples/quarterly-brief.pdf), page 1 reports revenue in thousands of US dollars. Table 1, row 3, column 2 contains **150**. The row label is **Q2 2025**. The header supplies a multiplier of 1,000, so the plotted amount is **150,000 USD**.

## Run the check

From the repository root, use Python 3.10 or later. The [export](../examples/quarterly.evidence.json) contains the structured output of [PDF Atlas](https://github.com/Curtain798/fieldwork-analytics/tree/main/pdf-atlas). The check runs offline with Python's standard library.

```python
import json
from pathlib import Path
from fieldwork.document import analyze

directory = Path("examples")
data = json.loads((directory / "quarterly.evidence.json").read_text("utf-8"))
report = analyze(data, source=(directory / "quarterly-brief.pdf").read_bytes())
fact = next(f for f in report["facts"] if f["id"] == "f5")
assert (fact["raw"], fact["scale"], fact["value"]) == ("150", 1000, 150000)
print(fact["quote"], fact["source_id"])
```

| Record | What to inspect |
| --- | --- |
| `p1-t1-r1-c2` | The column header supplies the currency and scale. |
| `p1-t1-r3-c1` | The row identifies the observation period. |
| `p1-t1-r3-c2` | The cell supplies the raw number. Row counts include the header. |
| `chart-1` and `f5` | The plotted point and numeric record must agree with each other and the recomputed amount. |
| `p1-l20` | The report attributes an increase to recovering demand. The previous and current amounts establish the direction of change. They cannot establish the cause. |

## What the checks cover

- Supply a `pdf-atlas/1` JSON object. To analyze another document, first generate its `evidence.json` with PDF Atlas. Keep exports local if the original contains sensitive information. They include extracted text.
- Supplying PDF bytes enables a SHA-256 comparison with the digest recorded in the export. The `source_verified` field reports only this match. The agent checks the export internally without rerunning OCR or comparing text to rendered pixels. An edited export can still carry the original digest.
- Only charted observations enter `facts`. Supported sources include single-header tables with periods down rows or across columns and explicit prose values with the metric and period in the same clause. Uncharted candidates remain in the original export. Missing values remain absent.
- The amount check supports ordinary signed decimal numbers, comma grouping, parentheses for negative values, percentages, common currencies, counts and named scales. Ambiguous or unsupported dimensions, merged headers, separate unit notes and inconsistent citations raise `ValueError`. Cited OCR tables need at least 85/100 confidence and cited OCR lines need at least 80/100.
- The `claims` list only exposes linked author quotations with matching observations, subjects and directions. The checker accepts simple changes between adjacent calendar years, quarters or months. Unsupported comparison wording or an unresolved source stops the check. Every claim carries `causal=False`. A document never supplies a causal explanation for the separate funnel or trial examples.

## Reproduce two regression checks

An early implementation accepted a table marked with OCR confidence 25/100. It also treated a statement about “net revenue” as a match for “revenue”. The revised checks reject both inputs. Run the tests from the repository root.

```sh
python -m unittest discover -s tests -p "test_document.py" -v
```
