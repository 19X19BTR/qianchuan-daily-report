"""分层、异常检测、动作建议。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .models import QUADRANTS, PlanStat, Summary


@dataclass
class QuadrantResult:
    key: str            # main / burn / potential / tail
    plans: list[PlanStat]

    @property
    def label(self) -> str:
        return QUADRANTS[self.key]

    @property
    def spend(self) -> Decimal:
        return sum((p.spend for p in self.plans), Decimal("0"))


@dataclass
class Finding:
    level: str      # risk / warn / good
    title: str
    detail: str
    action: str


def _median(values: list[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def classify(plans: list[PlanStat], target_roi: float = 2.0) -> dict[str, QuadrantResult]:
    """按「消耗是否高于中位数」×「ROI 是否达标」分四象限。

    用中位数而不是均值，避免一个巨量计划把所有人的门槛都拉高。
    """
    active = [p for p in plans if p.spend > 0]
    spend_line = _median([p.spend for p in active])

    buckets: dict[str, list[PlanStat]] = {k: [] for k in QUADRANTS}
    for plan in active:
        heavy = plan.spend >= spend_line
        good = plan.roi >= target_roi
        if heavy and good:
            buckets["main"].append(plan)
        elif heavy and not good:
            buckets["burn"].append(plan)
        elif not heavy and good:
            buckets["potential"].append(plan)
        else:
            buckets["tail"].append(plan)

    for key in buckets:
        buckets[key].sort(key=lambda p: p.spend, reverse=True)
    return {key: QuadrantResult(key, items) for key, items in buckets.items()}


def detect_findings(plans: list[PlanStat], summary: Summary, *, target_roi: float = 2.0,
                    min_spend_alert: float = 200.0,
                    yesterday: dict[str, PlanStat] | None = None,
                    roi_drop_ratio: float = 0.30,
                    low_ctr: float = 0.01) -> list[Finding]:
    """异常检测。yesterday 传入昨日同计划的字典，可做环比。"""
    out: list[Finding] = []

    # 1. 花钱不出单
    zero = [p for p in plans if p.spend >= Decimal(str(min_spend_alert)) and not p.has_sales]
    if zero:
        names = "、".join(f"{p.name}（{p.spend:.0f} 元）" for p in zero[:3])
        out.append(Finding(
            "risk", f"{len(zero)} 个计划花了钱没出单",
            names + ("……" if len(zero) > 3 else ""),
            "先看这三个计划的定向是否过宽、素材是否过了衰退期；今天先降价 20% 观察，不行就关。",
        ))

    # 2. 整体 ROI
    if summary.spend > 0:
        if summary.roi < target_roi * 0.6:
            out.append(Finding(
                "risk", f"整体 ROI {summary.roi:.2f} 远低于目标 {target_roi:.2f}",
                f"消耗 {summary.spend:.0f} 元，成交 {summary.revenue:.0f} 元。",
                "今天不要放量，先把 ROI 低于 1 的计划全部关掉，保住成本线。",
            ))
        elif summary.roi < target_roi:
            out.append(Finding(
                "warn", f"整体 ROI {summary.roi:.2f} 未达目标 {target_roi:.2f}",
                f"差 {(target_roi - summary.roi):.2f}，还在可调范围。",
                "把主力计划的预算往高 ROI 的素材倾斜，别平均分。",
            ))
        else:
            out.append(Finding(
                "good", f"整体 ROI {summary.roi:.2f} 达标",
                f"消耗 {summary.spend:.0f} 元，成交 {summary.revenue:.0f} 元，每单成本 {summary.cost_per_order:.0f} 元。",
                "保持当前预算节奏，把跑得好的素材记下来做同类延展。",
            ))

    # 3. 点击率过低
    low = [p for p in plans if p.impressions >= 1000 and p.ctr < low_ctr]
    if low:
        out.append(Finding(
            "warn", f"{len(low)} 个计划点击率低于 {low_ctr:.0%}",
            "、".join(p.name for p in low[:3]) + ("……" if len(low) > 3 else ""),
            "点击率低通常是素材前 3 秒没抓住人——换素材比调价有效。",
        ))

    # 4. 环比 ROI
    if yesterday:
        drops, rises = [], []
        for plan in plans:
            prev = yesterday.get(plan.name)
            if not prev or prev.spend == 0 or plan.spend == 0:
                continue
            if prev.roi == 0:
                continue
            delta = plan.roi / prev.roi - 1
            if delta <= -roi_drop_ratio:
                drops.append((plan, prev, delta))
            elif delta >= roi_drop_ratio:
                rises.append((plan, prev, delta))
        for plan, prev, delta in sorted(drops, key=lambda x: x[2])[:3]:
            out.append(Finding(
                "warn", f"{plan.name} ROI 环比下降 {abs(delta):.0%}",
                f"昨天 {prev.roi:.2f} → 今天 {plan.roi:.2f}，消耗 {prev.spend:.0f} → {plan.spend:.0f} 元。",
                "先看是不是昨天放量的后遗症；缩回昨天的预算观察一天。",
            ))
        for plan, prev, delta in sorted(rises, key=lambda x: -x[2])[:2]:
            out.append(Finding(
                "good", f"{plan.name} ROI 环比上升 {delta:.0%}",
                f"昨天 {prev.roi:.2f} → 今天 {plan.roi:.2f}。",
                "这个计划可以加 20% 预算试放量，别一次加太多。",
            ))

    # 5. 消耗集中度
    if summary.spend > 0 and len(plans) > 1:
        top_share = summary.spend_share(plans[0])
        if top_share >= 0.6:
            out.append(Finding(
                "risk", f"消耗集中度 {top_share:.0%}（{plans[0].name}）",
                "一天的钱大半花在一个计划上，它一崩当天就没量。",
                "把预算拆到 2–3 个计划，哪怕单计划效率低一点也要分散风险。",
            ))

    order_map = {"risk": 0, "warn": 1, "good": 2}
    return sorted(out, key=lambda f: order_map.get(f.level, 3))


def actions(quadrants: dict[str, QuadrantResult], target_roi: float) -> list[str]:
    """按象限给出「明天干什么」，具体到计划名。"""
    todo: list[str] = []
    burn = quadrants["burn"].plans
    if burn:
        names = "、".join(p.name for p in burn[:3])
        todo.append(f"关停/重做：{names}（消耗高、ROI 未达 {target_roi:.1f}）")
    potential = quadrants["potential"].plans
    if potential:
        names = "、".join(p.name for p in potential[:3])
        todo.append(f"加预算测试：{names}（ROI 达标但消耗低，加 20% 试放量）")
    main = quadrants["main"].plans
    if main:
        names = "、".join(p.name for p in main[:2])
        todo.append(f"保住主力：{names}（继续投，别动结构，只做素材迭代）")
    if not burn and not potential:
        todo.append("今天没有明显的加减仓对象，保持预算，重点做素材")
    todo.append("素材：把主力计划跑得最好的 2 条素材做同方向延展，明天上 3 条新的")
    return todo
