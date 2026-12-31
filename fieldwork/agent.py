"""Read-only investigation workflow. Facts and sentences share a single result."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from . import __version__, diagnostics, document, funnel, trials
from .planner import plan

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEFAULT_CUTOFF = "2026-06-01T00:00:00Z"
LIMIT = 4_000_000
PROMPTS = {
    "trials": [
        (
            "新版 AI 助手的试用转付费率下降了，要回滚吗？",
            "Trial conversion dropped. Should we roll back?",
        ),
        (
            "按渠道和试用前使用经历分层，结果如何？",
            "Compare the trial cohorts by channel and prior usage.",
        ),
        ("每百次使用的失败数和退款率变了吗？", "How did failures and refunds change?"),
        ("能证明是新版导致的吗？", "Did the release cause the decline?"),
    ],
    "funnel": [
        ("转化率降了多少？为什么？", "How much did conversion change and why?"),
        ("两个群体都进步了吗？", "Did both groups improve?"),
        ("调回原有客群占比呢？", "What if we held the original mix?"),
        (
            "是营销活动导致回访客减少吗？",
            "Did marketing cause the drop in returning visitors?",
        ),
    ],
    "document": [
        ("报告中的 150 是多少钱？", "What does 150 mean in the report?"),
        ("Q2 的收入为什么增加？", "How does the author explain Q2 revenue?"),
        ("Q3 报告的订单数是多少？", "How many orders were reported in Q3?"),
        ("能用 PDF 解释访客转化率吗？", "Can this PDF explain visitor conversion?"),
    ],
}


def pct(x):
    return "—" if x is None else f"{x * 100:.2f}".rstrip("0").rstrip(".") + "%"


def num(x):
    return "—" if x is None else f"{x:,.6f}".rstrip("0").rstrip(".")


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return data


def _invalid(_):
    raise ValueError("Non-finite JSON number")


def read_json(text):
    try:
        return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid)
    except RecursionError as exc:
        raise ValueError("JSON nesting limit exceeded") from exc


def _fact_candidates(rows, query):
    """Match metric, point, period and raw/display value without guessing a nearest number."""
    from decimal import Decimal

    def normalize(text):
        text = unicodedata.normalize("NFKC", text).casefold().replace("−", "-")
        return re.sub(
            r"第?([一二三四1-4])季度",
            lambda m: "q" + m[1].translate(str.maketrans("一二三四", "1234")),
            text,
        )

    q = normalize(query).replace("百分之", "%")
    facts = rows
    # A level is not evidence for a change, nor for a different financial metric.
    metrics = [
        r"revenue|营收|收入",
        r"orders?|订单",
        r"complaint|投诉",
        r"costs?|成本",
        r"expenses?|费用|开支",
        r"profits?|利润",
        r"margin|毛利率",
        r"net revenue|净收入|净营收",
        r"gross revenue|总收入|总营收",
    ]
    if not re.search(r"why|explain|author|为什么|为何|解释|作者", q):
        metrics.append(
            r"growth|grew|change|increase|decrease|decline|difference|delta|yoy|qoq|"
            r"增速|增长|增量|增幅|增加|下降|变动|变化|环比|同比|差额"
        )
    for tokens in metrics:
        if re.search(tokens, q):
            facts = [f for f in facts if re.search(tokens, normalize(f["metric"]))]
    names = {normalize(f["metric"]) for f in facts}
    matches = {name for name in names if name and name in q}
    if matches:
        facts = [f for f in facts if normalize(f["metric"]) in matches]
    for field, pattern in {
        "page": r"page\s*(\d+)|第?\s*(\d+)\s*页",
        "table": r"table\s*(\d+)|表\s*(\d+)",
        "row": r"row\s*(\d+)|第?\s*(\d+)\s*行",
        "column": r"col(?:umn)?\s*(\d+)|第?\s*(\d+)\s*列",
    }.items():
        for left, right in re.findall(pattern, q):
            facts = [f for f in facts if f[field] == int(left or right)]
        q = re.sub(pattern, " ", q)
    # A four-digit amount such as 2000 can also look like a calendar year.
    period = r"q\d+|(?<![\d.+-])(?<!\d,)(?:19|20)\d\d(?!\d|[.,]\d)"
    known = {
        token for f in rows for token in re.findall(period, normalize(f["period"]))
    }
    periods = set()
    for match in re.finditer(period, q):
        token = match[0]
        if (
            token in known
            or token.startswith("q")
            or re.match(r"\s*年", q[match.end() :])
            or re.search(r"(?:\bin|\byear|q\d+)\s*$", q[: match.start()])
        ):
            periods.add(token)
    if periods:
        facts = [
            f
            for f in facts
            if periods.issubset(re.findall(period, normalize(f["period"])))
        ]
        q = re.sub(period, lambda m: " " if m[0] in periods else m[0], q)

    # Use the same vocabulary as the evidence validator. "unit" alone can
    # also be an inquiry about the header rather than a quantity of items.
    dimensions = {
        document._TOKENS[m[0]]
        for m in document._DIMENSION.finditer(q)
        if m[0] != "unit"
    }
    scales = {d for d in dimensions if isinstance(d, int)}
    units = dimensions - scales
    if "CNY" in units:
        units -= {"¥", "元"}
    if len(scales) > 1 or len(units) > 1:
        return []
    if units:
        facts = [f for f in facts if f["unit"] in units]
    scale = next(iter(scales), 1)
    for raw in document._NUMERIC.findall(q):
        amount = Decimal(raw.replace(",", ""))
        # Bare numbers may identify raw cells. A stated denomination must
        # match the value in base units, even if a raw cell is numerically equal.
        facts = [
            f
            for f in facts
            if Decimal(str(f["value"])) == amount * scale
            or (not dimensions and Decimal(str(f["value"])) == amount * f["scale"])
        ]
    return facts


class Investigation:
    def __init__(self, action, question, lang, demo):
        self.action = action
        self.zh = lang == "zh"
        self.out = {
            "schema": "fieldwork-agent/1",
            "version": __version__,
            "question": question,
            "case": action.case,
            "lang": lang,
            "intent": action.intent,
            "planner": action.method,
            "demo": demo,
            "sources": [],
            "trace": [],
            "findings": [],
            "next": [],
            "metrics": [],
            "data": {},
            "causal": False,
            "status": "observed",
        }
        self.step("plan", self.t("选择数据和分析工具", "Select source and tool"))

    def t(self, zh, en):
        return zh if self.zh else en

    def pp(self, x):
        if x is None:
            return "—"
        return f"{x:+.2f}".rstrip("0").rstrip(".").replace("-", "−") + self.t(
            " 个百分点", " pp"
        )

    def step(self, tool, note):
        self.out["trace"].append({"tool": tool, "note": note})

    def record(self, name, data):
        b = data.encode("utf-8") if isinstance(data, str) else data
        if len(b) > LIMIT:
            raise ValueError("Each input is limited to 4 MB.")
        self.out["sources"].append(
            {"name": name, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
        )

    def finding(self, title, text, cite):
        self.out["findings"].append({"title": title, "text": text, "cite": cite})

    def metric(self, label, value, note=""):
        self.out["metrics"].append({"label": label, "value": value, "note": note})

    def finish(self, title, answer, status="observed"):
        self.out.update(title=title, answer=answer, status=status)
        self.step("decision", status)
        return self.out

    def refuse(self, reason):
        if reason == "undefined_rate":
            self.step(
                "funnel.denominator",
                self.t("整期访客为零，停止计算", "Stop at zero total visitors"),
            )
            self.out["next"].append(
                self.t(
                    "检查统计窗口及访客记录是否完整。",
                    "Verify the date window and visitor coverage.",
                )
            )
            return self.finish(
                self.t("分母无效", "Invalid denominator"),
                self.t(
                    "如果整期访客为零，则转化率未定义，不能记作 0%。",
                    "With zero visitors in a period the conversion rate is undefined. Leave it missing.",
                ),
                "insufficient",
            )
        self.step("scope", self.t("不跨来源推断", "Keep evidence sets separate"))
        self.out["next"].append(
            self.t(
                "选择对应的数据集，或试试示例问题。",
                "Select the matching source or try a suggested question.",
            )
        )
        why = {
            "unknown": self.t(
                "这个问题超出当前工具能验证的范围。",
                "No available tool can verify this request.",
            ),
            "conflict": self.t(
                "这几份数据没有共同的业务标识和时间口径。不能把报表里的解释套用到访客或版本变化上。",
                "The sources have no verified shared population and time window. A claim in one cannot explain a change in another.",
            ),
            "wrong_source": self.t(
                "当前数据集不包含所需字段。请先切换数据集。",
                "This question needs a different source. Switch datasets first.",
            ),
        }
        return self.finish(
            self.t("需要更多证据", "More evidence needed"), why[reason], "insufficient"
        )

    def conversion(self, text, audit, baseline, compare):
        t, pp = self.t, self.pp
        d = funnel.analyze(text, baseline=baseline, compare=compare)
        if len(d["segments"]) > 128:
            raise ValueError("Use up to 128 segments.")
        self.step(
            "funnel.analyze",
            t(
                "分组计数，用分数复核总变化",
                "Recompute counts and reconcile effects using fractions",
            ),
        )
        if audit is not None:
            self.record("funnel.evidence.json", audit)
            funnel.verify(read_json(audit), d)
            self.step(
                "funnel.verify",
                t(
                    "原始 CSV 与 Funnel Audit 证据一致",
                    "Input digest and recomputed results agree with Funnel Audit",
                ),
            )
        self.out["data"] = d
        a, b = d["periods"]["baseline"], d["periods"]["comparison"]
        eff = d["effects"]
        for x in (a, b):
            self.metric(
                x["label"], pct(x["rate"]), f"{x['conversions']} / {x['visitors']}"
            )
        self.metric(
            t("总变化", "Change"), pp(eff["change_pp"]), t("转化率", "Conversion")
        )
        overall = f"{pct(a['rate'])} → {pct(b['rate'])} ({pp(eff['change_pp'])})"
        lines = []
        for s in d["segments"]:
            lines.append(
                f"{s['segment']}  {pct(s['base_rate'])} → {pct(s['comp_rate'])}"
            )
        self.finding(
            t("分组转化率", "Segment rates"), "  ·  ".join(lines[:8]), "segments"
        )
        within, mix = pp(eff["within_pp"]), pp(eff["mix_pp"])
        effects = t(
            f"组内表现贡献 {within}，客群占比变化贡献 {mix}。",
            f"Within-group rates contributed {within}. Traffic mix contributed {mix}.",
        )
        if eff["entry_exit_pp"]:
            effects += t(" 进入或退出客群贡献 ", " Entry and exit contributed ") + pp(
                eff["entry_exit_pp"]
            )
        self.finding(t("贡献拆分", "Change breakdown"), effects, "effects")
        if d["checks"]["strict_simpson_reversal"]:
            self.step(
                "reversal",
                t(
                    "组内和总体方向相反",
                    "Every active group moved against the aggregate",
                ),
            )
        self.out["next"].append(
            t(
                "按渠道复核访客识别规则和回访客人数。",
                "Check visitor definitions and returning counts by channel.",
            )
        )
        if self.action.intent == "cause":
            self.step(
                "causality",
                t("无活动曝光记录或对照组", "No linked exposure or control group"),
            )
            return self.finish(
                t("不能确定具体原因", "Cause remains unverified"),
                t(
                    f"观测到 {overall}。数据没有活动曝光、分流或对照记录，无法证明因果关系。",
                    f"Observed {overall}. No campaign exposure, assignment or control is available to establish cause.",
                ),
                "insufficient",
            )
        if self.action.intent == "counterfactual":
            share = self.action.share
            shares = {s["segment"]: s["base_weight"] for s in d["segments"]}
            if self.action.original_mix:
                value = d["counterfactual_rate"]
                mixname = t("基准期的占比", "the original shares")
            elif share is None:
                return self.finish(
                    t("请明确客群占比", "Specify the visitor mix"),
                    t(
                        "此情景固定比较期转化率。请指定某组的流量占比，或要求恢复基准期占比。",
                        "This scenario holds later conversion rates fixed. Specify a group's traffic share or ask for the original mix.",
                    ),
                    "insufficient",
                )
            else:
                if len(shares) != 2:
                    return self.finish(
                        t("需要两组客群", "Two groups required"),
                        t(
                            "只有两组时，才能从一组占比推算另一组。",
                            "A single share determines the remaining mix only for two groups.",
                        ),
                        "insufficient",
                    )
                raw = unicodedata.normalize("NFKC", self.out["question"])
                q = raw.casefold()

                def mentioned(label):
                    name = unicodedata.normalize("NFKC", label).casefold()
                    if (
                        name == "a"
                    ):  # Distinguish code A from the English article in "B had a share".
                        return re.search(
                            r"(?<![A-Za-z0-9_])A(?![A-Za-z0-9_])", raw
                        ) or re.search(
                            r"\b(?:group|segment)\s+a\b|(?<![a-z0-9_])a组", q
                        )
                    return (
                        re.search(
                            r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])", q
                        )
                        or (name == "returning" and re.search("回访|老客", q))
                        or (name == "new" and "新客" in q)
                    )

                options = [name for name in shares if mentioned(name)]
                if share == 0.5 and re.search(
                    r"各(?:占)?一半|各半|half and half|half each", q
                ):
                    options = [next(iter(shares))]
                if len(options) != 1:
                    return self.finish(
                        t("需要明确分组", "Name the segment"),
                        t(
                            "请指定一个分组及其占比。",
                            "Specify one group and its share.",
                        ),
                        "insufficient",
                    )
                selected = options[0]
                shares = {
                    name: share if name == selected else 1.0 - share for name in shares
                }
                value = (
                    None
                    if any(
                        shares[s["segment"]] and s["comp_rate"] is None
                        for s in d["segments"]
                    )
                    else funnel.what_if(d, selected, share)
                )
                mixname = f"{selected} = {pct(share)}"
            self.step("funnel.what_if", mixname)
            if value is None:
                return self.finish(
                    t("缺少可用转化率", "Missing rates"),
                    t(
                        "有客群在比较期未出现，不能补零。",
                        "A group with positive scenario weight has no observed comparison rate.",
                    ),
                    "insufficient",
                )
            self.out["scenario"] = {"rate": value, "weights": mixname, "shares": shares}
            return self.finish(
                t(f"假设情景下为 {pct(value)}", f"Scenario result · {pct(value)}"),
                t(
                    f"保持比较期各组转化率不变，采用{mixname}。实际观测值仍为 {pct(b['rate'])}。",
                    f"Using {mixname} at the later group rates. Observed conversion remains {pct(b['rate'])}.",
                ),
                "scenario",
            )
        if self.action.intent == "segments":
            return self.finish(
                t("逐组比较", "Segment comparison"), "  ·  ".join(lines[:8])
            )
        return self.finish(t("总体转化率 ", "Overall conversion · ") + overall, effects)

    def drill_down(self, data):
        """Inspect a worsening aggregate before recommending an investigation."""
        t = self.t
        analysis = diagnostics.investigate(data)
        data["diagnostics"] = analysis
        for signal in analysis["signals"]:
            metric = signal["metric"]
            matches, excluded = signal["matched"], signal["excluded"]
            self.step(
                "trials.inspect_" + metric,
                t(
                    f"比较 {matches} 个有分母的分层，跳过 {excluded} 个不可比分层",
                    f"Compared {matches} matched groups, excluded {excluded} without support",
                ),
            )
            name = (
                t("使用失败率", "Failure rate")
                if metric == "failures"
                else t("付费账号退款率", "Refund rate")
            )
            p = signal["peak"]
            if not p:
                self.finding(
                    name,
                    t(
                        "可比组内未见上升。请复核客群占比及缺失分组。",
                        "No increase in matched groups. Check mix and unmatched groups.",
                    ),
                    "strata",
                )
                continue
            group = (
                p["channel"]
                + " · "
                + (
                    t("用过免费版", "Prior free use")
                    if p["prior_free"]
                    else t("未用过免费版", "No prior free use")
                )
            )
            counts = " → ".join(f"{x}/{y}" for x, y in (p["base"], p["current"]))
            detail = f"{group} · {counts} ({self.pp(p['delta_pp'])})"
            if p["sparse"]:
                detail += t(
                    "。分母或账号数不足 10，仅供排查。",
                    " · Fewer than 10 observations or accounts in a cell. Treat as a lead only.",
                )
            self.finding(
                name + t("升幅最大的分组", " · Largest observed increase"),
                detail,
                " → ".join(x for x in (p["base_id"], p["current_id"]) if x) or "strata",
            )

    def rollout(self, text, as_of):
        t, pp = self.t, self.pp
        d = trials.analyze(text, as_of=as_of)
        self.out["data"] = d
        ck = d["checks"]
        self.step(
            "trials.cohort",
            t(
                f"去重后有 {ck['eligible_accounts']} 个账号已观察满七天",
                f"{ck['eligible_accounts']} accounts completed a seven-day window",
            ),
        )
        self.step(
            "trials.stratify",
            t(
                "按渠道和首次试用前的使用记录分层",
                "Stratify by channel and previous free usage",
            ),
        )
        for row in d["versions"][:2]:
            self.metric(
                row["version"], pct(row["rate"]), f"{row['payers']} / {row['accounts']}"
            )
        c = d["comparison"]
        if not c:
            return self.finish(
                t("需要两个版本", "Two versions required"),
                t(
                    "必须恰好有两个有成熟样本的版本才能比较。",
                    "Provide exactly two versions with mature cohorts.",
                ),
                "insufficient",
            )
        a, b = d["versions"]
        self.metric(
            t("总变化", "Change"),
            pp(c["delta_pp"]),
            t("七天内付费", "7-day conversion"),
        )
        overall = f"{pct(a['rate'])} → {pct(b['rate'])} ({pp(c['delta_pp'])})"
        flags = c["flags"]
        shift = f"{pct(a['prior_free_accounts'] / a['accounts'])} → {pct(b['prior_free_accounts'] / b['accounts'])}"
        if c["comparable"]:
            within, mix = pp(c["standardized_delta_pp"]), pp(c["mix_pp"])
            explanation = t(
                f"组内付费率贡献 {within}，构成变化贡献 {mix}。试用前用过免费版的账号占比为 {shift}。",
                f"Within-group rates contributed {within} and mix contributed {mix}. Prior free usage shifted {shift}.",
            )
            self.step(
                "trials.decompose",
                t(
                    "各层均有重叠样本，贡献之和与总变化一致",
                    "Matched strata and reconciled the contributions",
                ),
            )
        else:
            explanation = t(
                "存在缺失分层或每层不足 10 个账号，不作标准化比较。",
                "Unmatched strata or fewer than 10 accounts per cell. Standardization withheld.",
            )
            self.step("trials.support", explanation)
        quality = t(
            f"每百次使用失败数 {num(a['failures_per_100'])} → {num(b['failures_per_100'])}，付费账号退款率 {pct(a['refund_rate'])} → {pct(b['refund_rate'])}。",
            f"Failures per 100 uses {num(a['failures_per_100'])} → {num(b['failures_per_100'])}. Refunds per payer {pct(a['refund_rate'])} → {pct(b['refund_rate'])}.",
        )
        missing = "missing_usage" in flags or "missing_payers" in flags
        if missing:
            quality += t(
                " 破折号表示缺少分母，该指标无法比较。",
                " A dash indicates a missing denominator. That comparison is unavailable.",
            )
        self.finding(t("客群构成", "Cohort mix"), explanation, "strata")
        self.finding(t("使用质量", "Quality signals"), quality, "versions")
        self.step(
            "trials.guardrails",
            ", ".join(flags) or t("未发现描述性上升", "No observed increase"),
        )
        if ck["version_switches"]:
            self.finding(
                t("版本切换", "Version switches"),
                t(
                    f"{ck['version_switches']} 个账号有跨版本试用，按首次分组。",
                    f"Assigned {ck['version_switches']} switching account{'s' if ck['version_switches'] != 1 else ''} by first trial.",
                ),
                "checks",
            )
        risk = bool(
            {"failure_rate_increase", "refund_rate_increase"}.intersection(flags)
        )
        if risk:
            self.drill_down(d)
            self.out["next"].append(
                t(
                    "暂缓扩大流量，先按版本核对失败日志、受影响账号和退款原因。",
                    "Hold expansion while checking failure logs, affected accounts and refunds by version.",
                )
            )
        if missing:
            self.out["next"].append(
                t(
                    "存在无效分母。补齐使用和付费样本再比较。",
                    "Some denominators are missing. Check usage and payer coverage.",
                )
            )
        self.out["next"].append(
            t(
                "复核分流、版本切换和同期活动，设计可比对照后再决定是否回滚。",
                "Check assignment, crossovers and campaigns. Compare controlled cohorts before a rollback decision.",
            )
        )
        self.step(
            "causality",
            t("没有随机分流或可识别的因果对照", "No verified causal design"),
        )
        if self.action.intent == "quality":
            return self.finish(
                t("失败与退款", "Failures and refunds"),
                quality,
                "insufficient" if missing else "review" if risk else "observed",
            )
        if self.action.intent == "strata":
            return self.finish(
                t("分层之后的变化", "After stratification"),
                explanation,
                "observed" if c["comparable"] else "insufficient",
            )
        title = (
            t("先排查体验问题，暂缓扩大流量", "Investigate before expanding")
            if risk
            else t("核对分流后再决定", "Check assignment before deciding")
        )
        if self.action.intent == "cause":
            title = t("不能证明是版本导致", "No verified version effect")
        return self.finish(
            title,
            t(
                f"七天试用转付费率 {overall}。仅凭这组观察数据，不能判定版本是原因，也不足以决定全面回滚。",
                f"Seven-day trial conversion moved {overall}. These observations cannot establish a version effect or justify a full rollback on their own.",
            ),
            "insufficient"
            if self.action.intent == "cause" or not c["comparable"]
            else "review",
        )

    def lookup(self, text, source):
        d = document.analyze(read_json(text), source=source)
        self.out["data"] = d
        t = self.t
        self.step(
            "document.validate",
            t(
                "核对原值、单位、位置和证据引用",
                "Check raw values, units and source locations",
            ),
        )
        facts = _fact_candidates(d["facts"], self.out["question"])
        self.step(
            "document.lookup",
            t(f"找到 {len(facts)} 条匹配记录", f"{len(facts)} matching observations"),
        )
        self.out["next"].append(
            t(
                "核对原表表头、期间和单位，另找证据验证作者的解释。",
                "Check the original period and unit. Seek independent evidence for explanations.",
            )
        )
        if not facts:
            return self.finish(
                t("找不到匹配的数值", "No matching observation"),
                t("请核对指标、原始金额和期间。", "Check metric, amount and period."),
                "insufficient",
            )
        for f in facts[:8]:
            self.finding(
                f["metric"] + " · " + f["period"],
                f"{f['quote']} → {num(f['value'])} {f['unit']} · p. {f['page']}",
                f["source_id"],
            )
        if len(facts) > 1:
            return self.finish(
                t("请指定一个期间和指标", "Specify one period and metric"),
                t(
                    "多个数值符合条件，详见证据。",
                    "Multiple values match. Inspect the source rows.",
                ),
                "insufficient",
            )
        f = facts[0]
        self.out["selected"] = f["id"]
        self.metric(t("原始记录", "Original"), str(f["raw"]), f["source_id"])
        self.metric(t("单位倍率", "Scale"), "× " + num(f["scale"]), f["unit"])
        self.metric(t("页码", "Page"), str(f["page"]), f["period"])
        amount = f"{num(f['value'])} {f['unit']}"
        detail = t(f"第 {f['page']} 页", f"Page {f['page']}")
        if f["table"] is not None:
            detail += t(
                f"表 {f['table']} 第 {f['row']} 行第 {f['column']} 列",
                f", table {f['table']}, row {f['row']}, column {f['column']}",
            )
        detail += f" · {f['header']} · {f['raw']} × {num(f['scale'])} = {amount}"
        if self.action.intent in ("statement", "cause"):
            claims = [c for c in d["claims"] if c["fact_id"] == f["id"]]
            for c in claims:
                self.finding(t("作者的说法", "Author's statement"), c["quote"], c["id"])
            self.step(
                "document.claims",
                t(
                    "区分作者表述与因果证据",
                    "Separate a reported claim from causal evidence",
                ),
            )
            return self.finish(
                t("没有独立的因果证据", "Causation is unverified"),
                t("作者写道", "The author states ") + "“" + claims[0]["quote"] + "”"
                if claims
                else t("没有匹配的解释。", "No matching explanation."),
                "insufficient",
            )
        return self.finish(amount, detail)


def investigate(
    question: str,
    *,
    case="auto",
    lang="zh",
    text=None,
    audit=None,
    source=None,
    baseline="before",
    compare="after",
    as_of=None,
    model=None,
) -> dict:
    """Run exactly one source scope. Never supplement a private upload with example data."""
    if lang not in ("zh", "en"):
        raise ValueError("Language must be zh or en.")
    if text is not None and (not isinstance(text, str) or case == "auto"):
        raise ValueError("Specify a source type and a UTF-8 text input.")
    action = plan(question, case, model)
    case = action.case
    demo = text is None
    run = Investigation(action, question, lang, demo)
    if action.intent in {"wrong_source", "unknown", "conflict", "undefined_rate"}:
        return run.refuse(action.intent)
    if demo and (audit is not None or source is not None):
        raise ValueError("A companion file needs an explicit input.")
    if (audit is not None and case != "funnel") or (
        source is not None and case != "document"
    ):
        raise ValueError("Unexpected companion file.")
    filename = {
        "funnel": "funnel.csv",
        "document": "quarterly.evidence.json",
        "trials": "trials.csv",
    }[case]
    if demo:
        text = (EXAMPLES / filename).read_bytes().decode()
        if case == "document":
            source = (EXAMPLES / "quarterly-brief.pdf").read_bytes()
        if case == "funnel" and (baseline, compare) == ("before", "after"):
            audit = (EXAMPLES / "funnel.evidence.json").read_bytes().decode()
    run.record(filename if demo else "input" + Path(filename).suffix, text)
    if case == "document":
        if source is not None:
            run.record("source.pdf", source)
        return run.lookup(text, source)
    if case == "funnel":
        return run.conversion(text, audit, baseline, compare)
    if as_of is None and not demo:
        raise ValueError(
            "Set an explicit UTC cutoff for trial events. 请指定 UTC 观察截止时间。"
        )
    return run.rollout(text, DEFAULT_CUTOFF if as_of is None else as_of)
