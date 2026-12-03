"""评测指标计算。

口径来自 docs/PRD.md 第九章。四个指标：
- 规则层准确率：规则命中且标注为驳回的条数 / 规则命中总条数
- 语义层准确率：语义层结论与标注一致的条数 / 语义层处理总条数
- 误拒率：应通过但被驳回的条数 / 应通过总条数
- 转人工率：转人工条数 / 总条数
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable


@dataclass
class EvalRecord:
    """一条评测记录。"""

    id: str
    category: str
    expected: str
    expected_layer: str
    actual: str = ""
    actual_layer: str = ""
    confidence: float | None = None
    has_evidence: bool = False


def load_eval_set(path: str) -> list[EvalRecord]:
    """从 JSONL 文件加载评测集。"""
    import json

    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            records.append(
                EvalRecord(
                    id=d["id"],
                    category=d["category"],
                    expected=d["expected"],
                    expected_layer=d["expected_layer"],
                )
            )
    return records


def compute_metrics(records: Iterable[EvalRecord]) -> dict:
    """计算四项评测指标。

    Args:
        records: 带 actual 字段的评测记录集合。actual 为空表示未完成评测。

    Returns:
        指标字典，含分子分母与数值，便于追溯。
    """
    records = [r for r in records if r.actual]
    total = len(records)
    if total == 0:
        return {"error": "没有已完成的评测记录"}

    # 规则层准确率：规则命中且标注为驳回
    rule_hits = [r for r in records if r.actual_layer == "rule"]
    rule_correct = [r for r in rule_hits if r.expected == "驳回" and r.actual == "驳回"]

    # 语义层准确率：语义层结论与标注一致
    semantic = [r for r in records if r.actual_layer == "semantic"]
    semantic_correct = [r for r in semantic if r.expected == r.actual]

    # 误拒率：应通过但被驳回
    should_pass = [r for r in records if r.expected == "通过"]
    false_reject = [r for r in should_pass if r.actual == "驳回"]

    # 转人工率
    escalated = [r for r in records if r.actual == "转人工"]

    # 可追溯率
    traceable = [r for r in records if r.has_evidence]

    def ratio(num: int, den: int) -> float:
        return round(num / den, 4) if den else 0.0

    return {
        "total": total,
        "rule_accuracy": {
            "correct": len(rule_correct),
            "total": len(rule_hits),
            "value": ratio(len(rule_correct), len(rule_hits)),
        },
        "semantic_accuracy": {
            "correct": len(semantic_correct),
            "total": len(semantic),
            "value": ratio(len(semantic_correct), len(semantic)),
        },
        "false_reject_rate": {
            "count": len(false_reject),
            "total": len(should_pass),
            "value": ratio(len(false_reject), len(should_pass)),
        },
        "escalation_rate": {
            "count": len(escalated),
            "total": total,
            "value": ratio(len(escalated), total),
        },
        "traceability_rate": {
            "count": len(traceable),
            "total": total,
            "value": ratio(len(traceable), total),
        },
        "layer_distribution": dict(Counter(r.actual_layer for r in records)),
    }


def format_report(metrics: dict) -> str:
    """把指标字典格式化成可读报告。"""
    if "error" in metrics:
        return metrics["error"]

    lines = [
        "# 评测报告",
        "",
        f"评测条数：{metrics['total']}",
        "",
        "| 指标 | 数值 | 分子/分母 | 目标 |",
        "|---|---|---|---|",
    ]
    goals = {
        "rule_accuracy": "100%",
        "semantic_accuracy": "≥85%",
        "false_reject_rate": "≤5%",
        "escalation_rate": "≤30%",
        "traceability_rate": "100%",
    }
    names = {
        "rule_accuracy": "规则层准确率",
        "semantic_accuracy": "语义层准确率",
        "false_reject_rate": "误拒率",
        "escalation_rate": "转人工率",
        "traceability_rate": "可追溯率",
    }
    for key in ["rule_accuracy", "semantic_accuracy", "false_reject_rate", "escalation_rate", "traceability_rate"]:
        m = metrics[key]
        num_key = "correct" if "correct" in m else "count"
        lines.append(
            f"| {names[key]} | {m['value']:.2%} | {m[num_key]}/{m['total']} | {goals[key]} |"
        )

    lines.extend(["", "## 层级分布", ""])
    for layer, count in metrics["layer_distribution"].items():
        lines.append(f"- {layer}: {count}")

    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="计算报销审核 Agent 评测指标")
    parser.add_argument("--results", required=True, help="评测结果 JSONL 路径（含 actual 字段）")
    parser.add_argument("--out", help="报告输出路径")
    args = parser.parse_args()

    recs = load_eval_set(args.results)
    m = compute_metrics(recs)
    report = format_report(m)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report + "\n")
        print(f"报告已写入 {args.out}")
    print(report)
