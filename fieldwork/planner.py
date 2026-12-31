"""Bounded bilingual intent selection. Only optional routing uses a local model."""

from __future__ import annotations

import http.client
import json
import re
import unicodedata
from dataclasses import dataclass

TOOLS = {
    "trials": ("rollout", "quality", "strata", "cause"),
    "funnel": ("change", "segments", "counterfactual", "cause"),
    "document": ("amount", "statement", "cause"),
}
DEFINITIONS = {
    "rollout": "Review trial-to-paid cohorts and rollout decision.",
    "quality": "Inspect reliability, failures or refunds.",
    "strata": "Break down trial conversion by channel and previous free usage.",
    "change": "Reconcile overall funnel conversion change.",
    "segments": "Compare visitor segments.",
    "counterfactual": "Hold conversion rates fixed and vary the visitor mix.",
    "amount": "Find a reported amount, unit or source.",
    "statement": "Retrieve the author's explanation for a reported change.",
    "cause": "Assess a causal or attribution question. Evidence is observational.",
    "unknown": "Out of scope, unsupported operation or unclear question.",
}


@dataclass(frozen=True)
class Plan:
    case: str
    intent: str
    method: str
    share: float | None = None
    original_mix: bool = False


_MIX = (
    r"占(?:比|到|据)?|比重|比例|份额|权重|构成|流量分配|"
    r"\b(?:mix|shares?|weights?|proportions?|split|distribution|make up|made up|accounts? for|"
    r"of (?:all |total |the )?traffic)\b"
)
_ORIGINAL = (
    r"原有|原来|原先|原始|原(?=占比|构成|比例)|之前|此前|基准|期初|不变|调回|恢复|"
    r"\b(?:original|baseline|initial|previous|earlier|prior|same|unchanged|restore)\b"
)
_PERCENT = r"(?<![\d.,])([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*%"


def _scenario(q: str) -> Plan:
    """An unspecified scenario needs clarification, never an implicit baseline."""
    unclear = Plan("funnel", "counterfactual", "rules")
    if "%" not in q and re.search(r"各(?:占)?一半|各半|half and half|half each", q):
        return Plan("funnel", "counterfactual", "rules", 0.5)
    if not re.search(_MIX, q):
        return unclear
    matches = list(re.finditer(_PERCENT, q.replace("−", "-")))
    half = re.search(r"一半|各半|\bhalf\b", q)
    if (
        q.count("%") != len(matches)
        or len(matches) > 1
        or (not matches and re.search(r"\d|[一二两三四五六七八九]成", q))
    ):
        raise ValueError(
            "Specify one share as a percentage, for example 40%. 请用一个百分数表示占比。"
        )
    if not matches and not half:
        clauses = re.split(
            r"[,;，；。]|但|且|转化率?|\b(?:but|and|conversion|rates?)\b", q
        )
        baseline = any(
            re.search(_ORIGINAL, part) and re.search(_MIX, part) for part in clauses
        )
        return Plan("funnel", "counterfactual", "rules", original_mix=baseline)
    # Bind the number to a share, not a conversion rate or a relative change.
    target = matches[0] if matches else half
    before, after = q[: target.start()], q[target.end() :]
    parts = re.split(_MIX, before)
    if len(parts) == 1 and not re.match(
        r"\s*(?:of (?:all |total |the )?)?(?:traffic|visitors?|份额|占比|shares?|weight)\b",
        after,
    ):
        return unclear
    if re.search(
        r"转化|(?:增长|提高|上升|下降|减少|增加|变动)(?!到|至)|convert|conversion|\brates?\b|\bby\s*$",
        parts[-1],
    ) or re.match(r"\s*(?:higher|lower|more|less|increase|decrease|增长|下降)", after):
        return unclear
    share = float(target[1]) / 100 if matches else 0.5
    if not 0 <= share <= 1:
        raise ValueError("Share must be 0–100%. 占比应在 0% 至 100% 之间。")
    return Plan("funnel", "counterfactual", "rules", share)


def _ollama(question: str, case: str, model: str) -> str:
    """A local model may choose a tool, but cannot supply prose, data or code."""
    if not re.fullmatch(r"[a-zA-Z0-9_./:-]{1,128}", model) or "cloud" in model.lower():
        raise ValueError("Choose an installed local Ollama model.")
    choices = [*TOOLS[case], "unknown"]
    schema = {
        "type": "object",
        "properties": {"intent": {"type": "string", "enum": choices}},
        "required": ["intent"],
        "additionalProperties": False,
    }
    prompt = "Choose one intent for this question. Return JSON only.\n"
    prompt += "\n".join(f"{key}: {DEFINITIONS[key]}" for key in choices)
    body = {
        "model": model,
        "stream": False,
        "format": schema,
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": question},
        ],
    }
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=25)
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Local model unavailable.")
        result = json.loads(json.loads(response.read(65536))["message"]["content"])
        if (
            not isinstance(result, dict)
            or set(result) != {"intent"}
            or result["intent"] not in choices
        ):
            raise ValueError("Unrecognized model response.")
        return result["intent"]
    finally:
        conn.close()


def plan(question: str, case: str = "auto", model: str | None = None) -> Plan:
    if case not in (*TOOLS, "auto"):
        raise ValueError("Choose trials, funnel, document or auto.")
    if not isinstance(question, str) or not question.strip() or len(question) > 600:
        raise ValueError("Enter a question of 1–600 characters.")
    q = unicodedata.normalize("NFKC", question).casefold()

    def has(pattern):
        return bool(re.search(pattern, q))

    doc = has(
        r"pdf|报告中|报表|表头|第.页|金额|美元|营收|收入|订单|投诉|revenue|quarter|\bq[1-4]\b|usd|document|report(?:ed)?\b|complaint|orders?\b|\b150\b"
    )
    trials = has(
        r"版本|上线|回滚|试用|付费|退款|失败|故障|灰度|发布|试验|trial|roll.?back|rollout|deploy|release|refund|fail|\bversions?\b|\bv[12]\b"
    )
    funnel = has(
        r"回访|新客|老客|客群|访客|漏斗|辛普森|visitor|returning|funnel|simpson"
    )
    rate = has(r"转化|转付|convert|conversion|两个群体|两组|both groups")
    cause = has(
        r"导致|造成|引起|归因|因果|是因为|证明|营销|广告|推广|活动引发|\bcaus|attribut|marketing|campaign|responsible|due to|because of|\bprove\b|blame"
    )
    if (doc and (trials or funnel or rate)) or (trials and funnel):
        return Plan(case if case != "auto" else "funnel", "conflict", "boundary")
    target = "document" if doc else "trials" if trials else "funnel" if funnel else None
    if case == "auto":
        case = target or (
            "trials" if has("分层|渠道|channel|护栏|新版|guardrail") else "funnel"
        )
    elif target and target != case:
        return Plan(case, "wrong_source", "boundary")
    if case == "funnel" and has(
        r"(?<![回新老])(?:整期|当期|总)?访客(?:人数|总数|数|量)?(?:为|是|等于|有|只有)?\s*(?:零|0)(?![\d.%])|(?<![\w.,])(?:zero|no|0)\s+(?:total\s+)?visitors\b"
    ):
        return Plan(case, "undefined_rate", "boundary")
    if cause:
        return Plan(case, "cause", "boundary")
    if has(r"预测|下个月|forecast|predict|天气|weather|股价|利润|profit|salary"):
        return Plan(case, "unknown", "boundary")
    intent = "unknown"
    if case == "trials":
        if has(
            r"退款|失败|故障|refund|fail|reliab|quality|质量|护栏|guardrail"
        ) and not has("回滚|roll.?back"):
            intent = "quality"
        elif has(r"渠道|分层|分组|strat|channel|breakdown|group|segment|构成"):
            intent = "strata"
        elif (
            trials or rate or has("发布|建议|比较|决策|recommend|decision|ship|compare")
        ):
            intent = "rollout"
    elif case == "document":
        if has("为什么|解释|作者|为何|声明|why|claim|author|explain") and not has(
            r"单位|千|换算|unit|scale|150"
        ):
            intent = "statement"
        elif doc or has("多少|哪里|来源|source|amount|value|页码|单位"):
            intent = "amount"
    else:
        if (
            has(
                r"假如|假设|如果|调回|恢复|不变|固定|原有|原来|一半|各半|\b(?:if|held|hold|counterfactual|half)\b"
            )
            or has(_MIX)
            and ("%" in q or has(_ORIGINAL))
        ):
            return _scenario(q)
        elif has(
            r"两组|群体|分组|各组|分群|各自|进步|segment|both|each|groups?|breakdown"
        ):
            intent = "segments"
        elif (
            funnel
            or rate
            or has(r"变化|下降|跌|下滑|drop|change|decline|fall|mix|为什么")
        ):
            intent = "change"
    # Safeguards and numeric parameters take precedence over language routing.
    if model and intent not in ("counterfactual", "statement"):
        try:
            proposed = _ollama(question, case, model)
            if proposed in ("counterfactual", "unknown") and intent != "unknown":
                return Plan(case, intent, "rules-fallback")
            return Plan(case, proposed, "ollama")
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
        ):
            return Plan(case, intent, "rules-fallback")
    return Plan(case, intent, "rules")
