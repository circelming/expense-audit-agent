"""规则引擎与三层路由的单元测试。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.auditor import audit
from src.rules.engine import Expense, check_rules, needs_manual


def exp(**kwargs):
    base = dict(
        id="T-001",
        amount=320.0,
        invoice_no="INV-T-001",
        invoice_type="餐饮",
        expense_type="招待费",
        date="2026-11-05",
        reason="客户来访工作午餐",
    )
    base.update(kwargs)
    return Expense(**base)


def test_rule_r1_single_limit():
    r = check_rules(exp(amount=6000.0))
    assert r.hit and r.rule_id == "R1"


def test_rule_r1_boundary_pass():
    r = check_rules(exp(amount=5000.0))
    assert not r.hit


def test_rule_r1_boundary_fail():
    r = check_rules(exp(amount=5000.01))
    assert r.hit and r.rule_id == "R1"


def test_rule_r2_duplicate():
    r = check_rules(exp(invoice_no="INV-OLD"), {"INV-OLD"})
    assert r.hit and r.rule_id == "R2"


def test_rule_r3_type_mismatch():
    r = check_rules(exp(invoice_type="餐饮", expense_type="交通费"))
    assert r.hit and r.rule_id == "R3"


def test_rule_r4_date_out_of_range():
    r = check_rules(exp(date="2026-09-01"))
    assert r.hit and r.rule_id == "R4"


def test_missing_field():
    r = check_rules(exp(amount=None))
    assert not r.hit


def test_manual_high_amount():
    manual, reason = needs_manual(exp(amount=12000.0))
    assert manual and "强制人工" in reason


def test_manual_boundary():
    manual, _ = needs_manual(exp(amount=10000.0))
    assert manual


def test_audit_rule_hit_skips_llm():
    result = audit(exp(amount=6000.0))
    assert result.conclusion == "驳回"
    assert result.layer == "rule"
    assert result.rule_id == "R1"
    assert result.versions["rule"] == "v1.0"


def test_audit_high_amount_manual():
    result = audit(exp(amount=12000.0))
    assert result.conclusion == "转人工"
    assert result.layer == "manual"


def test_audit_semantic_pass():
    result = audit(exp())
    assert result.conclusion == "通过"
    assert result.layer == "semantic"
    assert result.evidence


def test_audit_missing_field_manual():
    result = audit(exp(reason=None))
    assert result.conclusion == "转人工"
    assert result.layer == "manual"


def test_audit_traceability():
    result = audit(exp())
    assert set(result.versions.keys()) == {"rule", "prompt", "policy"}
