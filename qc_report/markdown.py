"""Markdown 日报渲染：直接能粘进钉钉/飞书。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from .analysis import Finding, QuadrantResult, actions
from .models import QUADRANTS, PlanStat, Summary

LEVEL_EMOJI = {"risk": "🔴", "warn": "🟡", "good": "🟢"}


def _money(value: Decimal | float) -> str:
    amount = float(value)
    if abs(amount) >= 10000:
        return f"{amount / 10000:.2f} 万"
    return f"{amount:,.0f}"


def _plan_table(plans: list[PlanStat], summary: Summary) -> str:
    if not plans:
        return "_今日没有在投计划。_"
    lines = [
        "| 计划 | 消耗 | 成交 | ROI | 订单 | 每单成本 | 点击率 | 消耗占比 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for plan in plans:
        lines.append(
            f"| {plan.name} | {_money(plan.spend)} | {_money(plan.revenue)} | "
            f"{plan.roi:.2f} | {plan.orders} | {plan.cost_per_order:.0f} | "
            f"{plan.ctr:.2%} | {summary.spend_share(plan):.1%} |"
        )
    return "\n".join(lines)


def _kpi_line(summary: Summary) -> str:
    return (f"**消耗** {_money(summary.spend)} 元 ｜ "
            f"**成交** {_money(summary.revenue)} 元 ｜ "
            f"**整体 ROI** {summary.roi:.2f} ｜ "
            f"**每单成本** {summary.cost_per_order:.0f} 元 ｜ "
            f"**在投计划** {summary.active_plans} 个")


def _findings_block(findings: list[Finding]) -> str:
    if not findings:
        return "_今天没有触发任何异常规则。_"
    lines = []
    for item in findings:
        emoji = LEVEL_EMOJI.get(item.level, "·")
        lines.append(f"- {emoji} **{item.title}**")
        lines.append(f"  - 现状：{item.detail}")
        lines.append(f"  - 动作：{item.action}")
    return "\n".join(lines)


def _quadrant_block(quadrants: dict[str, QuadrantResult], target_roi: float) -> str:
    rows = ["| 分类 | 计划数 | 消耗 | 说明 |", "| --- | ---: | ---: | --- |"]
    notes = {
        "main": f"消耗高且 ROI ≥ {target_roi:.1f}，继续投",
        "burn": f"消耗高但 ROI < {target_roi:.1f}，要动刀",
        "potential": f"消耗低但 ROI ≥ {target_roi:.1f}，值得放量",
        "tail": "消耗低且 ROI 不达标，先放着或关掉",
    }
    for key, label in QUADRANTS.items():
        result = quadrants[key]
        rows.append(f"| {label} | {len(result.plans)} | {_money(result.spend)} | {notes[key]} |")
    return "\n".join(rows)


def render_markdown(plans: list[PlanStat], findings: list[Finding],
                    quadrants: dict[str, QuadrantResult], summary: Summary,
                    *, day: date, target_roi: float = 2.0) -> str:
    """生成完整日报 Markdown。"""
    active = [p for p in plans if p.spend > 0]
    todo = actions(quadrants, target_roi)

    parts = [
        f"# 千川投流日报 · {day:%Y-%m-%d}",
        "",
        _kpi_line(summary),
        "",
        "## 一、今日数据",
        "",
        _plan_table(active, summary),
        "",
        "### 计划分层",
        "",
        _quadrant_block(quadrants, target_roi),
        "",
        "## 二、异常与归因",
        "",
        _findings_block(findings),
        "",
        "## 三、明日动作",
        "",
    ]
    for index, item in enumerate(todo, 1):
        parts.append(f"{index}. {item}")
    parts += ["", "---", "", "_由 qianchuan-daily-report 生成，指标口径见 README_", ""]
    return "\n".join(parts)
