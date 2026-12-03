"""确定性规则层。

设计原则：命中即驳回，不调用模型，理由明确。规则是代码，不是 prompt。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional


SINGLE_LIMIT = 5000.0
MANUAL_LIMIT = 10000.0
VALID_INVOICE_TYPES = {"餐饮", "交通", "住宿", "办公用品"}
TYPE_EXPENSE_MAP = {
    "餐饮": {"招待费"},
    "交通": {"差旅费"},
    "住宿": {"差旅费"},
    "办公用品": {"办公费"},
}
REPORT_WINDOW_START = date(2026, 11, 1)
REPORT_WINDOW_END = date(2026, 11, 30)


@dataclass
class RuleResult:
    hit: bool
    rule_id: Optional[str] = None
    reason: Optional[str] = None


@dataclass
class Expense:
    id: str
    amount: Optional[float]
    invoice_no: Optional[str]
    invoice_type: Optional[str]
    expense_type: Optional[str]
    date: Optional[str]
    reason: Optional[str]


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def check_missing_fields(expense: Expense) -> bool:
    """关键字段缺失或无效，直接转人工，不做任何自动结论。"""
    fields = [
        expense.amount,
        expense.invoice_no,
        expense.invoice_type,
        expense.expense_type,
        expense.date,
        expense.reason,
    ]
    if any(v is None for v in fields):
        return True
    if isinstance(expense.reason, str) and not expense.reason.strip():
        return True
    if isinstance(expense.reason, str) and expense.reason.strip() in {"未知", "不详", "无", "?"}:
        return True
    # 非正数或极小金额都视为异常（TC-061 暴露：0.01 元不应交给模型判断）
    if expense.amount is not None and expense.amount < 1.0:
        return True
    if _parse_date(expense.date) is None:
        return True
    if expense.invoice_type not in VALID_INVOICE_TYPES:
        return True
    return False


def check_rules(
    expense: Expense,
    existing_invoice_numbers: set[str] | None = None,
) -> RuleResult:
    """执行确定性规则检查。命中任一规则即返回，不再继续。

    规则顺序：R1 单张超限 → R2 重复发票号 → R3 类型不符 → R4 日期越界。
    """
    if check_missing_fields(expense):
        return RuleResult(hit=False)

    existing_invoice_numbers = existing_invoice_numbers or set()

    if expense.amount is not None and expense.amount > SINGLE_LIMIT:
        return RuleResult(
            hit=True,
            rule_id="R1",
            reason=f"单张金额 {expense.amount:.2f} 元超过 {SINGLE_LIMIT:.0f} 元上限",
        )

    if expense.invoice_no in existing_invoice_numbers:
        return RuleResult(
            hit=True,
            rule_id="R2",
            reason=f"发票号 {expense.invoice_no} 已存在，疑似重复报销",
        )

    allowed = TYPE_EXPENSE_MAP.get(expense.invoice_type, set())
    if expense.expense_type not in allowed:
        return RuleResult(
            hit=True,
            rule_id="R3",
            reason=f"票据类型「{expense.invoice_type}」与费用类型「{expense.expense_type}」不符",
        )

    parsed_date = _parse_date(expense.date)
    if parsed_date is None or not (REPORT_WINDOW_START <= parsed_date <= REPORT_WINDOW_END):
        return RuleResult(
            hit=True,
            rule_id="R4",
            reason=f"发票日期 {expense.date} 不在报销周期 {REPORT_WINDOW_START} 至 {REPORT_WINDOW_END} 内",
        )

    return RuleResult(hit=False)


def needs_manual(expense: Expense) -> tuple[bool, str]:
    """判断是否需要强制人工接管。"""
    if expense.amount is not None and expense.amount >= MANUAL_LIMIT:
        return True, f"金额 {expense.amount:.2f} 元达到强制人工阈值 {MANUAL_LIMIT:.0f} 元"
    if check_missing_fields(expense):
        return True, "关键字段缺失或格式无效"
    return False, ""
