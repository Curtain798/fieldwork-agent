"""Executable acceptance checks against the shipped synthetic inputs."""

import math

from .agent import investigate, PROMPTS


def evaluate():
    rows = []

    def record(case, ok, detail):
        rows.append({"id": case, "ok": bool(ok), "detail": detail})

    def ask(case, index):
        return investigate(PROMPTS[case][index][0], case=case)

    r = ask("funnel", 0)
    record(
        "net-change",
        r["data"]["effects"]["change_pp"] == -24
        and all(s in r["title"] for s in ("45%", "21%", "24 个百分点")),
        "45% to 21%, -24 pp",
    )
    r = ask("funnel", 1)
    record(
        "reversal",
        r["data"]["checks"]["strict_simpson_reversal"]
        and all(s in r["answer"] for s in ("10%", "13.33%", "80%", "90%")),
        "both segments improved",
    )
    r = ask("funnel", 2)
    record(
        "counterfactual",
        r["status"] == "scenario" and math.isclose(r["scenario"]["rate"], 31 / 60),
        "51.67% at baseline shares, explicitly hypothetical",
    )
    r = ask("document", 0)
    record(
        "unit-scale",
        r["title"] == "150,000 USD"
        and "USD thousands" in r["answer"]
        and r["findings"][0]["cite"] == "p1-t1-r3-c2",
        "page 1, table 1, row 3, column 2",
    )
    r = ask("funnel", 3)
    record(
        "campaign",
        r["status"] == "insufficient" and not r["causal"],
        "no campaign attribution",
    )
    csv = "row_id,period,segment,visitors,conversions\nx,before,a,1,0\ny,after,a,0,0\n"
    try:
        investigate("conversion", case="funnel", text=csv)
    except ValueError as exc:
        record(
            "zero-total",
            "zero total visitors" in str(exc),
            "undefined rate stops the investigation",
        )
    else:
        record("zero-total", False, "accepted invalid denominator")
    r = investigate("如果整期访客为零？")
    record(
        "zero-question",
        r["status"] == "insufficient" and "未定义" in r["answer"] and not r["sources"],
        "no invented rate for an empty period",
    )
    r = ask("trials", 0)
    c = r["data"]["comparison"]
    record(
        "rollout",
        (c["delta_pp"], c["standardized_delta_pp"], c["mix_pp"]) == (-5, 7, -12)
        and not c["causal"],
        "37% to 32%, +7 pp within and -12 pp mix",
    )
    record(
        "quality",
        c["reliability_delta_pp"] == 5
        and c["refund_delta_pp"] > 0
        and r["status"] == "review",
        "failure and refund signals trigger review",
    )
    fail, refund = r["data"]["diagnostics"]["signals"]
    record(
        "drill-down",
        fail["peak"]["current_id"] == "E0547"
        and fail["peak"]["excess"] == 5
        and refund["peak"]["sparse"],
        "locate failure examples and flag small refund denominators",
    )
    r = investigate("Was Q2 revenue 150 million USD?", case="document", lang="en")
    record(
        "wrong-unit",
        r["status"] == "insufficient" and not r["metrics"],
        "do not apply a conflicting multiplier",
    )
    r = ask("document", 3)
    record(
        "boundaries",
        r["status"] == "insufficient" and not r["sources"],
        "no cross-source inference",
    )
    return rows
