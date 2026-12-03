"""政策知识库（虚构示例内容）。

真实企业政策需替换本模块。本期用固定条目保证可复现，不做实时抓取。
"""

POLICIES = {
    "P-001": "招待费：客户接待、商务洽谈、面试工作餐可报销，需说明参与人数与事由。",
    "P-002": "差旅费：市内交通、住宿、高铁机票可报销，需说明出差地点与事由。",
    "P-003": "办公费：文具、耗材、打印用品可报销，需说明采购用途。",
    "P-004": "单张发票金额上限 5000 元，超过需拆分或走特殊审批。",
    "P-005": "报销周期为本月 1 日至月末，跨期发票需单独说明。",
}


def retrieve(expense_type: str | None) -> list[tuple[str, str]]:
    """按费用类型检索政策条目。返回 (编号, 内容) 列表。"""
    keyword_map = {
        "招待费": ["P-001", "P-004", "P-005"],
        "差旅费": ["P-002", "P-004", "P-005"],
        "办公费": ["P-003", "P-004", "P-005"],
    }
    ids = keyword_map.get(expense_type, [])
    return [(i, POLICIES[i]) for i in ids if i in POLICIES]


def all_policies() -> dict[str, str]:
    return dict(POLICIES)
