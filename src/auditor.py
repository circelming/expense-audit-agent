"""三层路由主流程：规则层 → 语义层 → 人工接管。"""

from __future__ import annotations

from dataclasses import dataclass, field

from .llm.judge import judge
from .rules.engine import Expense, check_rules, needs_manual


@dataclass
class AuditResult:
    conclusion: str
    layer: str
    reason: str
    rule_id: str | None = None
    evidence: list[str] = field(default_factory=list)
    confidence: float | None = None
    versions: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "conclusion": self.conclusion,
            "layer": self.layer,
            "reason": self.reason,
            "rule_id": self.rule_id,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "versions": self.versions,
        }


VERSIONS = {"rule": "v1.0", "prompt": "v1.0", "policy": "v1.0"}


def audit(
    expense: Expense,
    existing_invoice_numbers: set[str] | None = None,
    mock: bool = True,
) -> AuditResult:
    """执行审核决策。

    顺序：人工阈值 → 规则层 → 语义层。
    规则命中直接驳回，不调用模型。
    """
    # 人工阈值优先于规则层：金额 ≥ 10000 时强制转人工。
    # 曾尝试改为规则优先，评测显示会把 12000/15000/20000 元单据全部
    # 按 R1 驳回，违背「高额必须人工确认」的产品定义，已回退。
    manual, manual_reason = needs_manual(expense)
    if manual:
        return AuditResult(
            conclusion="转人工",
            layer="manual",
            reason=manual_reason,
            versions=VERSIONS,
        )

    # 第一层：确定性规则
    rule = check_rules(expense, existing_invoice_numbers)
    if rule.hit:
        return AuditResult(
            conclusion="驳回",
            layer="rule",
            reason=rule.reason or "规则命中",
            rule_id=rule.rule_id,
            versions=VERSIONS,
        )

    # 第二层：语义判断
    semantic = judge(expense, mock=mock)
    return AuditResult(
        conclusion=semantic.conclusion,
        layer="semantic",
        reason=semantic.reason,
        evidence=semantic.evidence,
        confidence=semantic.confidence,
        versions=VERSIONS,
    )
