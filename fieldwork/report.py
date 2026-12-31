"""Export an investigation as standalone, printable HTML without active content."""

from html import escape
from math import isfinite


_STYLE = """
:root{--ink:#172e2b;--muted:#52655e;--line:#d5d9cf;--teal:#075b50;--paper:#fffdf6;
 --mint:#c9f0d9;--lilac:#d8cdf8;--amber:#f6deab}
*{box-sizing:border-box}
body{margin:0;background:#e6ebe4;color:var(--ink);font:16px/1.55 system-ui,"Microsoft YaHei",sans-serif}
main{margin:30px auto;max-width:940px;padding:min(4%,46px) min(5%,56px);background:var(--paper);overflow-wrap:anywhere}
header,footer,.byline{display:flex;align-items:center;justify-content:space-between;gap:1em;flex-wrap:wrap}
header{border-top:5px solid var(--teal);padding:14px 0 12px;border-bottom:1px solid var(--line)}
header b{font-size:1.08em;letter-spacing:-.03em}
header b::before{content:"";display:inline-block;width:.78em;height:.78em;margin-right:.5em;
 background:var(--teal);box-shadow:.21em -.21em var(--mint)}
header span,.byline,footer,code{font: .8em/1.5 ui-monospace,Consolas,monospace;color:var(--muted)}
.byline{margin-top:30px;letter-spacing:.05em;text-transform:uppercase}
mark{padding:.25em .72em;color:var(--ink);background:var(--mint);font-weight:700}
mark.review,mark.insufficient,mark.error{background:var(--amber)}
mark.scenario{background:var(--lilac)}
h1,h2,h3,p,ol,dl{margin:0}
h1{margin:12px 0;font:600 clamp(1.9rem,4.6vw,3.35rem)/1.07 Georgia,"Songti SC",serif;letter-spacing:-.04em}
:lang(zh-CN) h1{font-family:system-ui,"Microsoft YaHei",sans-serif;line-height:1.25;letter-spacing:-.025em}
.question{margin:20px 0 6px;font-size:.93em;color:var(--muted)}
.answer{font-size:1.12em;max-width:68ch}
section{margin-top:32px}
h2{font-size:1.23em;color:var(--teal);border-top:1.5px solid var(--teal);padding:9px 0}
h3{font-size:1em;margin-top:1em}
h2,h3,caption{break-after:avoid}
.finding{margin:.45em 0 .85em;break-inside:avoid}
.finding b{margin-right:.65em}
.finding code{display:block;margin-top:.16em}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:2px;margin-top:22px}
dl div{background:#edf3e9;padding:.85em 1em;min-width:0}
dt,small,.note,caption{color:var(--muted);font-size:.87em}
dd{margin:0;font-weight:650;font-size:1.68em;letter-spacing:-.03em;line-height:1.25;font-variant-numeric:tabular-nums}
dd small{display:block;font-size:.5em;letter-spacing:0;font-weight:400;margin-top:.4em}
.bar{height:7px;margin-top:.62em;display:block;background:#d6dfd5}
.bar i{display:block;height:100%;background:var(--teal)}
dl div:nth-child(2) i{background:#8164ac}
table{width:100%;border-collapse:collapse;font-size:.88em;text-align:left;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto;margin-top:1.1em}
caption{text-align:left;font-size:1em;margin-bottom:.42em;font-weight:650}
th,td{padding:.48em .55em;white-space:pre-line;border-bottom:1px solid var(--line);vertical-align:top}
th{background:#eef1e9;font-weight:600}
tbody th{background:transparent}
tr,li,dl div{break-inside:avoid}
ol{padding-left:1.5em}
li{padding-left:.2em;margin:.38em 0}
li::marker{font-weight:650;color:var(--teal)}
.note{margin-top:.7em}
.source{display:block;margin:.4em 0 .86em;overflow-wrap:anywhere}
footer{margin-top:2.2em;padding-top:1em;border-top:1px solid var(--line)}
@media(max-width:640px){
 main{margin:0;padding:18px}body{font-size:15px}.byline{gap:.5em}
 dl{grid-template-columns:1fr 1fr}dl div:last-child:nth-child(odd){grid-column:1/-1}
 table{min-width:530px}.scroll{border-right:1px solid var(--line)}
}
@page{margin:15mm}
@media print{
 body,main{margin:0;padding:0;background:white;max-width:none;font-size:10pt}
 *{print-color-adjust:exact;-webkit-print-color-adjust:exact}
 h1{font-size:24pt}section{margin-top:16pt}.byline,.question{margin-top:10pt}
 .scroll{overflow:visible;border:0}table{min-width:0;table-layout:fixed;font-size:8.5pt}
 thead{display:table-header-group}dl{grid-template-columns:repeat(3,1fr)}
 dl div:last-child:nth-child(odd){grid-column:auto}.answer{max-width:none}
}
"""


def _safe(value):
    return escape(str(value)) if value is not None else "—"


def _number(value):
    if not isinstance(value, (int, float)) or not isfinite(value):
        return "—"
    return f"{value:,.6f}".rstrip("0").rstrip(".")


def _percent(value):
    if value is None:
        return "—"
    return f"{100 * value:.2f}".rstrip("0").rstrip(".") + "%"


def _bar(rate):
    if type(rate) not in (int, float) or not 0 <= rate <= 1:
        return ""
    return f'<span class="bar" aria-hidden="true"><i style="width:{100 * rate:.4f}%"></i></span>'


def _table(caption, headers, rows):
    """Accept plain text cells only, including labels supplied by the user."""
    if not rows:
        return ""
    head = "".join(f'<th scope="col">{_safe(h)}</th>' for h in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{_safe(value)}</td>" for value in row[1:])
        body.append(f'<tr><th scope="row">{_safe(row[0])}</th>{cells}</tr>')
    return (
        f'<div class="scroll" tabindex="0"><table><caption>{_safe(caption)}</caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _section(title, body):
    return f"<section><h2>{_safe(title)}</h2>{body}</section>" if body else ""


def _note(text):
    return f'<p class="note">{_safe(text)}</p>'


def _summary(result, data):
    rates = []
    if result.get("case") == "trials":
        rates = [r.get("rate") for r in data.get("versions", [])]
    elif result.get("case") == "funnel":
        rates = [
            data.get("periods", {}).get(k, {}).get("rate")
            for k in ("baseline", "comparison")
        ]
    cards = []
    for i, metric in enumerate(result.get("metrics") or []):
        bar = _bar(rates[i]) if i < min(2, len(rates)) else ""
        cards.append(
            f"<div><dt>{_safe(metric.get('label'))}</dt><dd>{_safe(metric.get('value'))}"
            f"<small>{_safe(metric.get('note', ''))}</small></dd>{bar}</div>"
        )
    return "<dl>" + "".join(cards) + "</dl>" if cards else ""


def _trial_tables(d, t):
    def group(row):
        prior = t("有", "Yes") if row.get("prior_free") else t("无", "No")
        return f"{row.get('version')} / {row.get('channel')} / {prior}"

    def counts(row, a, b):
        return f"{row.get(a, '—')} / {row.get(b, '—')}"

    out = _table(
        t("七天内的使用情况", "Within seven days"),
        [
            t("版本", "Version"),
            t("付费 / 账号", "Paid / eligible"),
            t("失败 / 使用", "Failed / attempts"),
            t("每百次失败数", "Failures per 100"),
            t("退款 / 付费", "Refunded / paid"),
            t("退款率", "Refund rate"),
        ],
        [
            (
                r.get("version"),
                counts(r, "payers", "accounts"),
                counts(r, "failures", "uses"),
                _number(r.get("failures_per_100")),
                counts(r, "refunded_payers", "payers"),
                _percent(r.get("refund_rate")),
            )
            for r in d.get("versions", [])
        ],
    )
    key = t("版本 / 渠道 / 先前免费使用", "Version / channel / prior free use")
    out += _table(
        t("按首次试用分组", "Assignment by first trial"),
        [
            key,
            t("付费 / 账号", "Paid / eligible"),
            t("转化率", "Conversion"),
            t("失败 / 使用", "Failed / attempts"),
            t("退款账号", "Refunded payers"),
        ],
        [
            (
                group(r),
                counts(r, "payers", "accounts"),
                _percent(r.get("rate")),
                counts(r, "failures", "uses"),
                r.get("refunded_payers"),
            )
            for r in d.get("strata", [])
        ],
    )
    out += _table(
        t("每组一个账号的事件编号", "Sample event IDs for one account per group"),
        [
            key,
            t("免费使用", "Free use"),
            t("试用", "Trial"),
            t("首次付费", "First paid"),
            t("失败", "Failed use"),
            t("退款", "Refund"),
        ],
        [
            (
                group(r),
                r.get("prior_free_id"),
                r.get("trial_id"),
                r.get("first_purchase_id"),
                r.get("failed_use_id"),
                r.get("refund_id"),
            )
            for r in d.get("evidence", [])
        ],
    )
    if d.get("as_of"):
        out += _note(
            t(
                "仅纳入截止前已观察满七天的账号。截止时间为 ",
                "Seven complete days required. Exclusive cutoff ",
            )
            + d["as_of"]
        )
    if out:
        out += _note(
            t(
                "按首次试用归组。组间的观测差异不足以证明版本的因果影响。",
                "First trial determines assignment. Observed differences cannot establish a release effect.",
            )
        )
    return out


def _funnel_tables(d, t):
    def ids(row, side):
        values = row.get(side + "_ids", [])
        shown = ", ".join(map(str, values[:10])) or "—"
        return shown + (f" … (+{len(values) - 10})" if len(values) > 10 else "")

    def count(row, side):
        return f"{row.get(side + '_conversions', '—')} / {row.get(side + '_visitors', '—')}\n{_percent(row.get(side + '_rate'))}"

    rows = d.get("segments", [])
    periods = d.get("periods", {})
    a, b = (
        periods.get(side, {}).get("label", "—") for side in ("baseline", "comparison")
    )
    out = _table(
        t("转化人数 / 访客人数", "Conversions / visitors"),
        [
            t("分组", "Group"),
            a,
            b,
            t("访客占比", "Visitor share"),
            t("贡献（百分点）", "Contribution (pp)"),
        ],
        [
            (
                r.get("segment"),
                count(r, "base"),
                count(r, "comp"),
                f"{_percent(r.get('base_weight'))} → {_percent(r.get('comp_weight'))}",
                _number(r.get("change_pp")),
            )
            for r in rows
        ],
    )
    out += _table(
        t(
            "原始行编号，每组每期最多十条",
            "Source row IDs, first ten per group and period",
        ),
        [t("分组", "Group"), a, b],
        [(r.get("segment"), ids(r, "base"), ids(r, "comp")) for r in rows],
    )
    if out:
        out += _note(
            t(
                "贡献按两期平均权重和平均转化率拆分。流量结构变化的原因仍需独立证据。",
                "Effects use average weights and rates. A cause for the traffic shift needs independent evidence.",
            )
        )
    return out


def _document_table(d, selected, t):
    def location(row):
        parts = [t("页码", "Page") + " " + str(row.get("page", "—"))]
        if row.get("table") is not None:
            parts.extend(
                [
                    t("表", "Table") + " " + str(row["table"]),
                    t("行", "Row") + " " + str(row.get("row", "—")),
                    t("列", "Column") + " " + str(row.get("column", "—")),
                ]
            )
        return " · ".join(parts)

    facts = [f for f in d.get("facts", []) if not selected or f.get("id") == selected]
    out = _table(
        t("原文定位与单位换算", "Source location and unit conversion"),
        [
            t("表头或指标", "Header or metric"),
            t("期间", "Period"),
            t("原值 × 倍率", "Original × scale"),
            t("定位", "Location"),
            t("数值与表头编号", "Value and header IDs"),
        ],
        [
            (
                r.get("header"),
                r.get("period"),
                f"{r.get('raw')} × {_number(r.get('scale'))}\n{_number(r.get('value'))} {r.get('unit')}",
                location(r),
                "\n".join(
                    str(r[k]) for k in ("source_id", "header_source_id") if r.get(k)
                ),
            )
            for r in facts[:24]
        ],
    )
    if len(facts) > 24:
        out += _note(t("仅显示前 24 条记录。", "Only the first 24 records are shown."))
    for claim in d.get("claims", []):
        if selected and claim.get("fact_id") == selected:
            out += _note(
                t(
                    "作者表述，未独立验证因果关系",
                    "Author's statement, causality unverified",
                )
                + " · "
                + str(claim.get("quote"))
                + " · "
                + ", ".join(claim.get("source_ids", []))
            )
    if d:
        out += _note(
            t("已核对 PDF 文件摘要。", "The supplied PDF matches the recorded digest.")
            if d.get("source_verified")
            else t(
                "未核对原 PDF 文件，仅检查了证据文件中的记录。",
                "Original PDF unverified. Only the evidence records were checked.",
            )
        )
    for warning in d.get("warnings", []):
        out += _note(warning)
    return out


def render(result: dict) -> str:
    """Format an investigation or an error result. Rendering performs no I/O."""
    if not isinstance(result, dict):
        raise ValueError("Expected a result dictionary")
    zh = result.get("lang") == "zh"

    def t(cn, en):
        return cn if zh else en

    lang = "zh-CN" if zh else "en"
    kind = result.get("case")
    case = {
        "trials": t("版本调查", "Release review"),
        "funnel": t("转化分析", "Conversion analysis"),
        "document": t("文档核对", "Document review"),
    }.get(kind, t("调查报告", "Investigation"))
    statuses = {
        "observed": t("观测结果", "Observed"),
        "scenario": t("假设情景", "Scenario"),
        "insufficient": t("证据不足", "Insufficient evidence"),
        "review": t("需要复核", "Review"),
        "error": t("未完成分析", "Analysis unavailable"),
    }
    status = result.get("status")
    if result.get("error") or status not in statuses:
        status = "error"
    title = _safe(result.get("title") or statuses[status])
    answer = _safe(
        result.get("error")
        or result.get("answer")
        or t("没有可用的分析结果。", "No result available.")
    )
    demo = (
        t("模拟数据", "Synthetic data")
        if result.get("demo")
        else t("本地报告", "Local report")
    )
    data = result.get("data") or {}
    contents = [
        f"<header><b>Fieldwork Agent</b><span>{case} &nbsp; / &nbsp; {demo}</span></header>",
        f'<div class="byline"><span>{t("调查摘要", "Investigation brief")}</span><mark class="{status}">{statuses[status]}</mark></div>',
        f'<p class="question">{_safe(result.get("question", ""))}</p>',
        f'<h1>{title}</h1><p class="answer">{answer}</p>',
    ]
    if status != "error":
        contents.append(_summary(result, data))
        findings = "".join(
            f'<p class="finding"><b>{_safe(f.get("title"))}</b>{_safe(f.get("text"))}'
            f"<code>{_safe(f.get('cite', ''))}</code></p>"
            for f in result.get("findings") or []
        )
        contents.append(_section(t("调查发现", "Findings"), findings))
        if kind == "trials":
            details = _trial_tables(data, t)
        elif kind == "funnel":
            details = _funnel_tables(data, t)
        elif kind == "document":
            details = _document_table(data, result.get("selected"), t)
        else:
            details = ""
        contents.append(_section(t("数据与出处", "Evidence"), details))

    if result.get("next"):
        items = "".join(f"<li>{_safe(v)}</li>" for v in result["next"])
        contents.append(_section(t("下一步", "Next steps"), f"<ol>{items}</ol>"))

    audit = ""
    if status != "error" and data.get("checks"):
        checks = " · ".join(f"{k} = {v}" for k, v in sorted(data["checks"].items()))
        audit += f'<code class="source">{_safe(checks)}</code>'
    if result.get("trace"):
        steps = "".join(
            f"<li><code>{_safe(r.get('tool'))}</code> &nbsp; {_safe(r.get('note'))}</li>"
            for r in result["trace"]
        )
        audit += f"<ol>{steps}</ol>"
    for source in result.get("sources") or []:
        audit += (
            f"<h3>{_safe(source.get('name'))} · {_safe(source.get('bytes'))} {t('字节', 'bytes')}</h3>"
            f'<code class="source">SHA-256 &nbsp; {_safe(source.get("sha256"))}</code>'
        )
    contents.append(_section(t("核验与执行记录", "Checks and run history"), audit))
    contents.append(
        f"<footer><span>Fieldwork Agent {_safe(result.get('version', ''))}</span>"
        f"<span>{t('规划方式', 'Planner')} · {_safe(result.get('planner'))}</span></footer>"
    )
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">"
        f"<title>{title} · Fieldwork Agent</title><style>{_STYLE}</style></head>"
        f"<body><main>{''.join(contents)}</main></body></html>"
    )
