"""Validate PDF Atlas chart observations against their extracted sources.

The optional PDF check binds this export to supplied bytes. This module does
not run an independent PDF parser. See docs/document.md for supported layouts.
"""

import hashlib
import re
import unicodedata
from decimal import Decimal, localcontext


def _require(condition, reason):
    if not condition:
        raise ValueError(f"PDF Atlas: {reason}")


def _text(value):
    _require(isinstance(value, str) and value.strip(), "expected nonempty text")
    return value


def _items(value):
    _require(isinstance(value, list), "expected a list")
    return value


def _index(records, pattern):
    index = {}
    for record in _items(records):
        key = _text(record["id"])
        _require(
            re.fullmatch(pattern, key) and key not in index, "invalid or duplicate ID"
        )
        index[key] = record
    return index


def _readable(record, threshold):
    score = record.get("confidence")
    if score is None:
        return record.get("source") != "ocr" and record.get("method") != "ocr"
    return type(score) in (int, float) and threshold <= score <= 100


def _sources(data):
    total = data["page_count"]
    pages = _items(data["pages"])
    _require(type(total) is int and 0 < len(pages) <= total, "invalid page count")
    cells, lines = {}, {}
    for page_no, page in enumerate(pages, 1):
        _require(
            type(page["number"]) is int and page["number"] == page_no, "invalid page"
        )
        indexed = _index(page["lines"], rf"p{page_no}-l[1-9]\d*")
        lines.update(
            {key: line for key, line in indexed.items() if _readable(line, 80)}
        )
        tables = _index(page["tables"], rf"p{page_no}-t[1-9]\d*")
        for table_id, table in tables.items():
            if not _readable(table, 85):
                continue
            for row, values in enumerate(_items(table["rows"]), 1):
                for col, cell in enumerate(_items(values), 1):
                    if cell is not None:
                        _require(
                            isinstance(cell, str), "expected extracted text in cell"
                        )
                        cells[f"{table_id}-r{row}-c{col}"] = cell.strip()
    return cells, lines


# Fail closed on unsupported units. A raw dollar sign alone does not identify USD.
_CODES = {
    "USD": "US$|US dollars|US dollar|美元",
    "AUD": "A$|AU$|澳元",
    "EUR": "€|欧元",
    "GBP": "£|英镑",
    "CNY": "人民币|RMB",
    "JPY": "日元",
    "CAD": "CA$|加元",
    "HKD": "HK$|港元",
    "$": "",
    "元": "",
    "¥": "",
    "%": "percent|percentage|百分比",
    "pp": "percentage points|percentage point|个百分点",
    "bps": "basis points|basis point|基点",
    "orders": "order|订单|订单数|订单量",
    "users": "user|用户|用户数",
    "visitors": "visitor|访客",
    "people": "persons|人数",
    "units": "unit|件",
    "count": "数量",
    "days": "day|天",
    "hours": "hour|小时",
    "seats": "seat|座位",
    "cases": "case|例",
    "suppliers": "supplier|供应商",
    1000: "thousand|thousands|千|k",
    10000: "万",
    10**6: "million|millions|百万|mn|m",
    10**8: "亿",
    10**9: "billion|billions|十亿|bn|b",
    10**12: "trillion|trillions|万亿",
}
_TOKENS = {
    word.casefold(): code
    for code, synonyms in _CODES.items()
    for word in ([code] if isinstance(code, str) else []) + synonyms.split("|")
    if word
}
_DIMENSION = re.compile(
    r"(?<![a-z])(?:"
    + "|".join(map(re.escape, sorted(_TOKENS, key=len, reverse=True)))
    + r")(?![a-z])"
)
_NUMERIC = re.compile(r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)")


def _check_amount(raw, header, unit, scale, value):
    """Recompute magnitude independently of both plotted and exported values."""
    text = unicodedata.normalize("NFKC", raw).replace("−", "-").strip().casefold()
    accounting = text.startswith("(") and text.endswith(")")
    if accounting:
        text = text[1:-1].strip()
    hint = unicodedata.normalize("NFKC", header).casefold()
    _require(
        len(text) <= 128 and not re.search(r"[/‰\d]|\bper\b|每", hint),
        "unsupported amount",
    )
    number = _DIMENSION.sub(" ", text).strip()
    _require(_NUMERIC.fullmatch(number), "expected one exact amount")
    _require(not accounting or number[0] not in "+-", "ambiguous sign")
    found = {_TOKENS[m.group()] for m in _DIMENSION.finditer(f"{text} {hint}")}
    scales = {key for key in found if isinstance(key, int)}
    units = found - scales
    if "CNY" in units:
        units -= {"¥", "元"}
    if units & {"USD", "AUD", "HKD", "CAD"}:
        units.discard("$")
    _require(units == {unit}, "unit disagrees with source or is unsupported")
    _require(
        type(scale) is int and (scales or {1}) == {scale}, "scale disagrees with source"
    )
    _require(
        type(value) in (int, float) and abs(value) <= 2**53 - 1, "invalid numeric value"
    )
    with localcontext() as context:
        context.prec = 160
        expected = Decimal(number.replace(",", "")) * (-scale if accounting else scale)
    _require(expected == Decimal(str(value)), "raw amount × scale disagrees with value")


def _cell_location(fact, period, header, cells):
    source = fact["source_id"]
    table_id, row, col = re.fullmatch(r"(p\d+-t\d+)-r(\d+)-c(\d+)", source).groups()
    column_key = f"{table_id}-r1-c{col}"
    row_key = f"{table_id}-r{row}-c1"
    h, label = fact["header_source_id"], fact["label_source_id"]
    _require(
        row != "1" and col != "1" and {h, label} == {column_key, row_key},
        "header and label must identify the observation's row and column",
    )
    _require(
        cells[h] == header and cells[label] == period and cells[source] == fact["raw"],
        "cell text, header or period mismatch",
    )
    quote = f"{header} | {period} | {cells[source]}"
    _require(fact["quote"] == quote, "cell citation mismatch")
    return int(table_id.split("-t")[1]), int(row), int(col)


def _line_location(fact, period, header, lines):
    line = lines[fact["source_id"]]
    _require(
        "header_source_id" not in fact
        and "label_source_id" not in fact
        and not line.get("table_id"),
        "invalid narrative reference",
    )
    _require(line["text"] == fact["quote"], "quoted line mismatch")
    # Several years may appear on one line. Require all three fields in one
    # clause so a valid year cannot silently acquire a different year's result.
    clauses = re.split(r"[;；。!?！？，]|\.(?!\d)|,\s+(?=(?:In )?\d{4})", line["text"])
    amount = re.compile(r"(?<![\d.,+\-])" + re.escape(fact["raw"]) + r"\s*$")
    _require(
        any(
            period in clause
            and header.casefold() in clause.casefold()
            and amount.search(clause)
            for clause in clauses
        ),
        "narrative citation mismatch",
    )
    return None, None, None


def _observation(chart, point, record, cells, lines):
    _require(record["role"] == "measure", "chart references a non-measure")
    for field in (
        "source_id",
        "page",
        "unit",
        "scale",
        "value",
        "quote",
        "raw",
        "label_source_id",
        "header_source_id",
        "header_source_ids",
        "unit_source_id",
    ):
        _require(
            record.get(field) == point.get(field)
            and type(record.get(field)) is type(point.get(field)),
            f"inconsistent {field}",
        )
    _require(
        not record.get("unit_source_id") and not record.get("header_source_ids"),
        "separate unit citations and merged headers require manual review",
    )
    page = record["page"]
    source = _text(record["source_id"])
    _require(type(page) is int and source.startswith(f"p{page}-"), "page mismatch")
    header, metric = _text(chart["source_header"]), _text(chart["title"])
    simple = re.sub(r"\s*[(（][^()（）]*[)）]$", "", header).strip()
    _require(
        metric in {header, simple} and chart["unit"] == _text(record["unit"]),
        "chart title or unit mismatch",
    )
    period, raw = _text(point["label"]), _text(record["raw"])
    _check_amount(raw, header, record["unit"], record["scale"], record["value"])
    if source in cells:
        table, row, column = _cell_location(record, period, header, cells)
    else:
        table, row, column = _line_location(record, period, header, lines)
    return {
        "id": record["id"],
        "chart_id": chart["id"],
        "metric": metric,
        "period": period,
        "raw": raw,
        "header": header,
        "value": record["value"],
        "unit": record["unit"],
        "scale": record["scale"],
        "page": page,
        "table": table,
        "row": row,
        "column": column,
        "source_id": source,
        "header_source_id": record.get("header_source_id"),
        "label_source_id": record.get("label_source_id"),
        "quote": record["quote"],
    }


def _period(label):
    """Use ordinals to reject gaps in quoted year, quarter and month comparisons."""
    m = re.fullmatch(r"(?:(Q[1-4])\s+)?(\d{4})(?:-(0[1-9]|1[0-2])|年)?", label)
    _require(m, "unsupported comparison period")
    year = int(m[2])
    if m[1]:
        _require(label.endswith(m[2]), "ambiguous quarter")
        return "quarter", year * 4 + int(m[1][1])
    if m[3]:
        return "month", year * 12 + int(m[3])
    return "year", year


def _claim(link, relation, series, lines):
    """Expose a checked quotation as attribution only, never as a causal finding."""
    page, quote = relation["page"], _text(relation["quote"])
    ids = _items(relation["source_ids"])
    _require(
        relation["kind"] == "cause"
        and ids
        and link["relation_source_ids"] == ids
        and type(page) is type(link["page"]) is int
        and link["page"] == page,
        "invalid claim reference",
    )
    _require(
        all(s.startswith(f"p{page}-l") for s in ids)
        and quote in " ".join(lines[s]["text"] for s in ids),
        "unresolved claim quotation",
    )
    i = next(
        (i for i, obs in enumerate(series) if obs["period"] == link["point_label"]), 0
    )
    _require(i > 0, "claim has no earlier observation")
    previous, current = series[i - 1], series[i]
    grain, ordinal = _period(previous["period"])
    _require(
        _period(current["period"]) == (grain, ordinal + 1), "nonconsecutive comparison"
    )
    for prefix, obs in (("previous", previous), ("point", current)):
        _require(
            link[f"{prefix}_source_id"] == obs["source_id"]
            and type(link[f"{prefix}_value"]) is type(obs["value"])
            and link[f"{prefix}_value"] == obs["value"]
            and link[f"{prefix}_label"] == obs["period"],
            "claim disagrees with chart",
        )
    metric = _text(link["metric"])
    target = _text(relation["target"])
    _require(
        metric == current["metric"]
        and link["unit"] == current["unit"]
        and target in quote
        and _text(relation["source"]) in quote
        and current["period"] in quote,
        "unresolved claim metric or period",
    )
    subject = rf"(?:the\s+)?{re.escape(metric)}\s*"
    movement = re.sub(
        rf"(?:\bin\s+|在)?{re.escape(current['period'])}", "", target
    ).strip()
    delta = current["value"] - previous["value"]
    up = r"(?:rose|increased|grew|climbed|surged|增长|上升|增加|提高)"
    down = r"(?:fell|decreased|declined|dropped|shrank|下降|减少|下滑)"
    _require(
        delta != 0
        and re.fullmatch(subject + (up if delta > 0 else down), movement, re.I),
        "claim direction disagrees with observations",
    )
    return {
        "id": relation["id"],
        "metric": metric,
        "period": current["period"],
        "page": page,
        "quote": quote,
        "source_ids": list(ids),
        "fact_id": current["id"],
        "previous_fact_id": previous["id"],
        "causal": False,
    }


def analyze(evidence: dict, *, source: bytes | None = None) -> dict:
    """Return cited, charted facts and linked author claims or raise ValueError."""
    try:
        _require(evidence["schema_version"] == "pdf-atlas/1", "unsupported schema")
        digest = _text(evidence["sha256"])
        _require(re.fullmatch("[a-f0-9]{64}", digest), "invalid SHA-256")
        if source is not None:
            _require(
                isinstance(source, bytes)
                and hashlib.sha256(source).hexdigest() == digest,
                "PDF SHA-256 mismatch",
            )
        cells, lines = _sources(evidence)
        records = _index(evidence["facts"], r"f[1-9]\d*")
        charts = _index(evidence["charts"], r"chart-[1-9]\d*")
        relations = _index(evidence["relations"], r"relation-[1-9]\d*")
        series = {}
        used = set()
        for key, chart in charts.items():
            points = _items(chart["points"])
            _require(
                len(points) >= 2 and chart["type"] in ("bar", "line"), "invalid chart"
            )
            labels = set()
            series[key] = []
            for point in points:
                fact = _observation(
                    chart, point, records[point["fact_id"]], cells, lines
                )
                _require(
                    fact["period"] not in labels and fact["id"] not in used,
                    "repeated point",
                )
                series[key].append(fact)
                labels.add(fact["period"])
                used.add(fact["id"])
        claims = []
        linked = set()
        for link in _items(evidence["connections"]):
            key = link["chart_id"]
            _require(charts[key]["type"] == "line", "claim requires a time series")
            _require(link["relation_id"] not in linked, "ambiguous claim")
            linked.add(link["relation_id"])
            claims.append(
                _claim(link, relations[link["relation_id"]], series[key], lines)
            )
        return {
            "filename": _text(evidence["filename"]),
            "sha256": digest,
            "source_verified": source is not None,
            "page_count": evidence["page_count"],
            "facts": [fact for group in series.values() for fact in group],
            "claims": claims,
            "warnings": [_text(w) for w in _items(evidence["warnings"])],
        }
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError(
            "PDF Atlas: malformed structure or unresolved citation"
        ) from exc
