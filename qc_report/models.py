"""数据结构：一条计划的表现 + 分层结论。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class PlanStat:
    """一个千川计划当天的表现（只保留做日报需要的字段）。"""

    name: str
    spend: Decimal = Decimal("0")        # 消耗
    revenue: Decimal = Decimal("0")      # 成交金额
    orders: int = 0                       # 成交订单数
    impressions: int = 0                  # 展示数
    clicks: int = 0                       # 点击数

    # ---- 派生指标 ----
    @property
    def roi(self) -> float:
        """ROI = 成交金额 / 消耗。消耗为 0 时返回 0，避免除零。"""
        return float(self.revenue / self.spend) if self.spend else 0.0

    @property
    def ctr(self) -> float:
        """点击率 = 点击 / 展示。"""
        return self.clicks / self.impressions if self.impressions else 0.0

    @property
    def cpc(self) -> float:
        """平均点击成本 = 消耗 / 点击。"""
        return float(self.spend / self.clicks) if self.clicks else 0.0

    @property
    def cvr(self) -> float:
        """成交转化率 = 订单 / 点击。"""
        return self.orders / self.clicks if self.clicks else 0.0

    @property
    def cost_per_order(self) -> float:
        """每单成本 = 消耗 / 订单数。"""
        return float(self.spend / self.orders) if self.orders else 0.0

    @property
    def has_sales(self) -> bool:
        return self.orders > 0 and self.revenue > 0


# 四个象限的中文标签
QUADRANTS = {
    "main": "主力计划",
    "burn": "烧钱计划",
    "potential": "潜力计划",
    "tail": "尾部计划",
}


@dataclass
class Summary:
    """全天汇总。"""

    plans: list[PlanStat]

    @property
    def spend(self) -> Decimal:
        return sum((p.spend for p in self.plans), Decimal("0"))

    @property
    def revenue(self) -> Decimal:
        return sum((p.revenue for p in self.plans), Decimal("0"))

    @property
    def orders(self) -> int:
        return sum(p.orders for p in self.plans)

    @property
    def roi(self) -> float:
        return float(self.revenue / self.spend) if self.spend else 0.0

    @property
    def cost_per_order(self) -> float:
        return float(self.spend / self.orders) if self.orders else 0.0

    @property
    def active_plans(self) -> int:
        """有消耗的计划数（消耗 > 0）。"""
        return sum(1 for p in self.plans if p.spend > 0)

    def spend_share(self, plan: PlanStat) -> float:
        return float(plan.spend / self.spend) if self.spend else 0.0
