"""语义判断节点。

设计原则：输出结构化、证据必须来自政策库、低置信不硬判。
支持 mock 模式（不调 API，用规则模拟），便于本地跑评测。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from ..policy import retrieve


@dataclass
class SemanticResult:
    conclusion: str
    reason: str
    evidence: list[str]
    confidence: float


SYSTEM_PROMPT = """你是报销审核助手。基于给定政策判断报销单的「事由」与「费用类型」是否匹配、描述是否充分。

输出必须是 JSON，字段：
- conclusion: "通过" | "驳回" | "转人工"
- reason: 一句话说明
- evidence: 引用政策编号列表，必须是输入中给出的编号，不得编造
- confidence: 0-1 的数字

规则：
1. 找不到适用政策时，输出「转人工」，evidence 为空，不得编造条款。
2. 事由描述含糊（如「无」「不详」「?」）时输出「转人工」。
3. confidence 低于 0.6 时不要输出通过或驳回，输出「转人工」。
"""


def _build_prompt(expense, policies: list[tuple[str, str]]) -> str:
    pol_text = "\n".join(f"[{pid}] {text}" for pid, text in policies)
    return (
        f"费用类型：{expense.expense_type}\n"
        f"事由描述：{expense.reason}\n"
        f"金额：{expense.amount}\n\n"
        f"可用政策：\n{pol_text or '（无适用政策）'}"
    )


UNCERTAIN_WORDS = [
    "存疑", "不详", "未知", "无法归类", "条款矛盾", "缺失", "未录入",
    "特殊审批", "跨境", "外部制度", "相互矛盾", "未覆盖", "无对应",
]


def _mock_judge(expense, policies: list[tuple[str, str]]) -> SemanticResult:
    """mock 判断：事由有足够的中文描述且有政策即通过，否则转人工。

    这是刻意简化的基线，用来暴露「哪些判断不该交给模型」。
    """
    reason = (expense.reason or "").strip()
    if not policies:
        return SemanticResult("转人工", "政策库无适用条款", [], 0.3)
    if len(reason) < 4 or reason in {"未知", "不详", "无", "?"}:
        return SemanticResult("转人工", "事由描述过于简略", [], 0.4)
    if any(w in reason for w in UNCERTAIN_WORDS):
        return SemanticResult("转人工", "事由含糊或政策未覆盖，需人工确认", [], 0.45)
    return SemanticResult(
        "通过",
        f"事由「{reason}」与费用类型「{expense.expense_type}」匹配，描述充分",
        [pid for pid, _ in policies[:1]],
        0.9,
    )


def judge(expense, mock: bool = True) -> SemanticResult:
    """执行语义判断。

    Args:
        expense: Expense 对象
        mock: True 时用内置 mock 逻辑，不调 API
    """
    policies = retrieve(expense.expense_type)
    if mock or not os.getenv("OPENAI_API_KEY"):
        return _mock_judge(expense, policies)

    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_prompt(expense, policies)},
        ],
    )
    data = json.loads(response.choices[0].message.content)

    conclusion = data.get("conclusion", "转人工")
    if conclusion not in {"通过", "驳回", "转人工"}:
        conclusion = "转人工"

    valid_ids = {pid for pid, _ in policies}
    evidence = [e for e in data.get("evidence", []) if e in valid_ids]

    try:
        confidence = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0

    if confidence < 0.6:
        conclusion = "转人工"
    if conclusion != "转人工" and not evidence:
        conclusion = "转人工"

    return SemanticResult(conclusion, data.get("reason", ""), evidence, confidence)
