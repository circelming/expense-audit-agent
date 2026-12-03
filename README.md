# 智能报销审核 Agent

> 一个展示「AI 产品经理如何决定哪些判断不交给 AI」的项目。

报销审核里有两类判断：硬性违规（金额超限、重复发票）和语义合规（事由是否合理）。前者要求 100% 确定，后者需要语义理解。这个项目把两类判断拆成三层，让每一层只做自己擅长的事，并用 100 条评测集验证效果。

**这不是一个「调用大模型做审核」的 Demo。核心是决策边界的设计。**

---

## 一、业务痛点

财务审核报销单时，对每一单投入同等精力。但单据的性质完全不同：

- 单张 6000 元、发票号重复、日期越界——这些有明确规则，不需要人，更不需要模型。
- 「事由写的是出差但没写地点」「招待人数与金额不匹配」——这些规则写不出来，需要语义理解。
- 高额报销——错了代价大，模型不该做最终决定。

现状问题：硬性违规消耗人工；语义判断标准不一；缺少可追溯的审核依据。

## 二、产品设计：三层决策

| 层级 | 处理方式 | 典型场景 | 原则 |
|---|---|---|---|
| 第一层 | 代码规则 | 单张超限、重复发票号、类型不符、日期越界 | 命中即驳回，**不调用模型** |
| 第二层 | LLM + 政策 RAG | 事由合理性、费用类型匹配 | 输出结构化结论 + 政策依据 |
| 第三层 | 强制人工 | 高额 ≥ 10000、低置信、字段缺失 | 携带上下文移交，不硬判 |

**关键决策：人工阈值优先于规则层。** 金额 ≥ 10000 时直接转人工，即使它同时命中了单张超限规则。理由是「高额必须人工确认」属于产品定义，不能被规则覆盖。这个优先级曾经改反过，评测数据打脸后回退——过程记录在 [`docs/复盘与决策记录.md`](docs/复盘与决策记录.md)。

## 三、方案选型

| 方案 | 优点 | 问题 | 结论 |
|---|---|---|---|
| A. 纯规则引擎 | 100% 可复现、零成本 | 语义场景覆盖不了，规则爆炸 | 否决 |
| B. 纯 LLM 判断 | 实现快、覆盖广 | 硬性规则也会出错，不可控 | 否决 |
| C. 规则 + LLM + 人工 | 可控与覆盖兼顾 | 架构复杂度上升 | **采用** |

选 C 的理由：把确定性规则交给模型，等于主动引入幻觉风险。三层结构让「不需要智能的地方不智能」。

## 四、技术结构

```
报销单
  ↓
人工阈值判断（≥10000 → 转人工）
  ↓
规则层 R1-R4（命中 → 驳回，零模型调用）
  ↓
语义层（LLM + 政策库 RAG → 结构化结论）
  ↓
低置信 / 无政策依据 → 转人工
```

**输出契约**（每条结论必备）：

- conclusion：通过 / 驳回 / 转人工
- layer：由哪一层产生
- reason：一句话理由
- evidence：政策条款编号（不得编造）
- confidence：置信度
- versions：规则版本 / prompt 版本 / 政策版本

## 五、效果评估

100 条评测集，六类分布（常见合规 30 / 常见违规 25 / 信息缺失 15 / 口径冲突 10 / 边界 10 / 应拒答 10）。

| 指标 | 结果 | 目标 | 达标 |
|---|---|---|---|
| 规则层准确率 | **100%** (29/29) | 100% | 是 |
| 语义层准确率 | **94.12%** (32/34) | ≥85% | 是 |
| 误拒率 | **0%** (0/24) | ≤5% | 是 |
| 转人工率 | **45%** (45/100) | ≤30% | 否 |
| 可追溯率 | **100%** (100/100) | 100% | 是 |

**未达标项如实保留**：转人工率 45% 高于 30% 目标。当前用 mock 判断器跑通架构和指标口径，它刻意保守，把「事由含糊/政策未覆盖」全部转人工。接入真实 LLM 后需要用同一评测集复测，不能假设会变好。

完整报告：[`docs/评测报告.md`](docs/评测报告.md)

## 六、复盘：比代码更重要的部分

[`docs/复盘与决策记录.md`](docs/复盘与决策记录.md) 记录了三件代码里看不到的东西：

1. **一次失败的修订**：试图把规则层提到人工阈值之前，导致三张高额单据被错误驳回。原因是 R1 上限 5000，任何 ≥10000 的单据必然先命中 R1。回退。
2. **评测集自身也会标错**：TC-060 的标注与 PRD 规则冲突，是审视评测时才发现的。评测集不是天然正确的。
3. **成功的一项调整**：0.01 元这类极小金额从语义层挪回规则层直接转人工。

## 七、快速开始

```bash
python3 -m pip install pytest
python3 -m pytest tests/ -q        # 14 个测试

# 重跑评测
python3 - <<'PY'
import json, sys
sys.path.insert(0,'.')
from src.auditor import audit
from src.rules.engine import Expense
from src.eval.metrics import compute_metrics, format_report, EvalRecord

evals = [json.loads(l) for l in open('data/eval_set.jsonl', encoding='utf-8') if l.strip()]
results, seen = [], set()
for e in evals:
    exp = Expense(id=e['id'], amount=e['amount'], invoice_no=e['invoice_no'],
                  invoice_type=e['invoice_type'], expense_type=e['expense_type'],
                  date=e['date'], reason=e['reason'])
    r = audit(exp, existing_invoice_numbers=set(seen), mock=True)
    if e['invoice_no']: seen.add(e['invoice_no'])
    results.append({'id': e['id'], 'category': e['category'],
                    'expected': e['expected'], 'expected_layer': e['expected_layer'],
                    'actual': r.conclusion, 'actual_layer': r.layer,
                    'confidence': r.confidence, 'has_evidence': bool(r.evidence or r.reason)})
print(format_report(compute_metrics([EvalRecord(**r) for r in results])))
PY
```

接入真实 LLM：设置 `OPENAI_API_KEY` 环境变量，调用 `audit(expense, mock=False)`。政策库在 `src/policy.py`，全部为虚构示例内容。

## 八、文档清单

| 文档 | 内容 |
|---|---|
| [`docs/PRD.md`](docs/PRD.md) | 15 段完整 PRD，含 AI 行为约束三层、风险登记册 |
| [`docs/评测集说明.md`](docs/评测集说明.md) | 评测集结构、分布、标注原则 |
| [`docs/评测报告.md`](docs/评测报告.md) | 100 条评测结果 |
| [`docs/复盘与决策记录.md`](docs/复盘与决策记录.md) | 决策取舍、失败记录、面试讲解结构 |

---

*本项目为个人学习与作品展示用途。所有政策条款、发票号、业务数据均为虚构，不含真实企业制度或个人敏感信息。*
