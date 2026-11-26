#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""千川日报的单元测试（标准库 unittest）。"""
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qc_report.analysis import actions, classify, detect_findings  # noqa: E402
from qc_report.loaders import CsvSchemaError, load_plans  # noqa: E402
from qc_report.markdown import render_markdown  # noqa: E402
from qc_report.models import PlanStat, Summary  # noqa: E402


def plan(name="P", spend=100, revenue=300, orders=5, impressions=10000, clicks=100):
    return PlanStat(name, Decimal(str(spend)), Decimal(str(revenue)), orders,
                    impressions, clicks)


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    import csv
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return path


class TestPlanStat(unittest.TestCase):
    def test_派生指标(self):
        p = plan(spend=100, revenue=300, orders=5, impressions=10000, clicks=200)
        self.assertAlmostEqual(p.roi, 3.0)
        self.assertAlmostEqual(p.ctr, 0.02)
        self.assertAlmostEqual(p.cpc, 0.5)
        self.assertAlmostEqual(p.cvr, 0.025)
        self.assertAlmostEqual(p.cost_per_order, 20.0)
        self.assertTrue(p.has_sales)

    def test_除零保护(self):
        p = plan(spend=0, revenue=0, orders=0, impressions=0, clicks=0)
        self.assertEqual(p.roi, 0.0)
        self.assertEqual(p.ctr, 0.0)
        self.assertEqual(p.cpc, 0.0)
        self.assertEqual(p.cvr, 0.0)
        self.assertEqual(p.cost_per_order, 0.0)
        self.assertFalse(p.has_sales)


class TestLoaders(unittest.TestCase):
    def test_标准列名(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Path(tmp) / "p.csv",
                             ["计划名称", "消耗", "成交金额", "成交订单数", "展示数", "点击数"],
                             [["A计划", "1,200", "3,600", "30", "120000", "1800"]])
            plans = load_plans(path)
            self.assertEqual(plans[0].name, "A计划")
            self.assertEqual(plans[0].spend, Decimal("1200"))
            self.assertEqual(plans[0].orders, 30)

    def test_别名和货币符号(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Path(tmp) / "p.csv",
                             ["计划", "花费", "直接成交金额", "订单数"],
                             [["B计划", "¥800.5", "2000元", "17"]])
            plan0 = load_plans(path)[0]
            self.assertEqual(plan0.spend, Decimal("800.5"))
            self.assertEqual(plan0.revenue, Decimal("2000"))
            self.assertEqual(plan0.impressions, 0)   # 缺列时默认 0

    def test_按消耗降序(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Path(tmp) / "p.csv", ["计划名称", "消耗", "成交金额"],
                             [["小", "10", "30"], ["大", "999", "1000"], ["中", "100", "300"]])
            self.assertEqual([p.name for p in load_plans(path)], ["大", "中", "小"])

    def test_缺必需列报错(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Path(tmp) / "p.csv", ["计划名称", "成交金额"], [["A", "100"]])
            with self.assertRaises(CsvSchemaError) as ctx:
                load_plans(path)
            self.assertIn("消耗", str(ctx.exception))
            self.assertIn("实际读到的列", str(ctx.exception))

    def test_坏行报行号(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Path(tmp) / "p.csv", ["计划名称", "消耗", "成交金额"],
                             [["A", "100", "300"], ["B", "abc", "300"]])
            with self.assertRaises(CsvSchemaError) as ctx:
                load_plans(path)
            self.assertIn("第 3 行", str(ctx.exception))

    def test_文件不存在(self):
        with self.assertRaises(CsvSchemaError):
            load_plans("/tmp/绝对不存在_qc.csv")


class TestClassify(unittest.TestCase):
    def test_四象限划分(self):
        plans = [
            plan("主力", spend=1000, revenue=3000),    # 高消耗 + ROI 3 → main
            plan("烧钱", spend=900, revenue=100),      # 高消耗 + ROI 0.1 → burn
            plan("潜力", spend=50, revenue=300),       # 低消耗 + ROI 6 → potential
            plan("尾部", spend=40, revenue=20),        # 低消耗 + ROI 0.5 → tail
        ]
        result = classify(plans, target_roi=2.0)
        self.assertEqual([p.name for p in result["main"].plans], ["主力"])
        self.assertEqual([p.name for p in result["burn"].plans], ["烧钱"])
        self.assertEqual([p.name for p in result["potential"].plans], ["潜力"])
        self.assertEqual([p.name for p in result["tail"].plans], ["尾部"])

    def test_零消耗计划不进象限(self):
        plans = [plan("没花钱", spend=0, revenue=0, orders=0)]
        result = classify(plans)
        self.assertEqual(sum(len(r.plans) for r in result.values()), 0)

    def test_中位数分界(self):
        # 消耗 10/20/30/40，中位数 25 → 30、40 算高消耗
        plans = [plan("p1", spend=10, revenue=10), plan("p2", spend=20, revenue=20),
                 plan("p3", spend=30, revenue=30), plan("p4", spend=40, revenue=40)]
        result = classify(plans, target_roi=1.0)
        heavy = [p.name for p in result["main"].plans]
        self.assertEqual(heavy, ["p4", "p3"])

    def test_象限耗合计(self):
        plans = [plan("A", spend=100, revenue=300), plan("B", spend=200, revenue=100)]
        result = classify(plans, target_roi=2.0)
        total = sum(r.spend for r in result.values())
        self.assertEqual(total, Decimal("300"))


class TestFindings(unittest.TestCase):
    def test_花钱不出单(self):
        plans = [plan("哑火", spend=500, revenue=0, orders=0)]
        findings = detect_findings(plans, Summary(plans), min_spend_alert=200)
        self.assertTrue(any("没出单" in f.title for f in findings))
        self.assertEqual(findings[0].level, "risk")

    def test_小钱不出单不报(self):
        plans = [plan("小哑火", spend=50, revenue=0, orders=0)]
        findings = detect_findings(plans, Summary(plans), min_spend_alert=200)
        self.assertFalse(any("没出单" in f.title for f in findings))

    def test_整体roi三种情况(self):
        good = detect_findings([plan(spend=100, revenue=300)], Summary([plan(spend=100, revenue=300)]),
                               target_roi=2.0)
        self.assertTrue(any(f.level == "good" and "达标" in f.title for f in good))

        bad_plans = [plan(spend=100, revenue=100)]
        bad = detect_findings(bad_plans, Summary(bad_plans), target_roi=2.0)
        self.assertTrue(any(f.level == "risk" for f in bad))

        mid_plans = [plan(spend=100, revenue=150)]
        mid = detect_findings(mid_plans, Summary(mid_plans), target_roi=2.0)
        self.assertTrue(any(f.level == "warn" and "未达目标" in f.title for f in mid))

    def test_点击率过低(self):
        plans = [plan(spend=300, revenue=900, impressions=10000, clicks=50)]  # ctr 0.5%
        findings = detect_findings(plans, Summary(plans))
        self.assertTrue(any("点击率" in f.title for f in findings))

    def test_展示太少不判点击率(self):
        plans = [plan(spend=300, revenue=900, impressions=100, clicks=0)]
        findings = detect_findings(plans, Summary(plans))
        self.assertFalse(any("点击率" in f.title for f in findings))

    def test_环比下降和上升(self):
        today = [plan("A", spend=100, revenue=200)]      # ROI 2.0
        yesterday = {"A": plan("A", spend=100, revenue=400)}  # ROI 4.0 → 下降 50%
        findings = detect_findings(today, Summary(today), yesterday=yesterday)
        self.assertTrue(any("环比下降" in f.title for f in findings))

        today2 = [plan("A", spend=100, revenue=400)]
        yesterday2 = {"A": plan("A", spend=100, revenue=100)}
        findings2 = detect_findings(today2, Summary(today2), yesterday=yesterday2)
        self.assertTrue(any("环比上升" in f.title for f in findings2))

    def test_没有昨日数据不算环比(self):
        plans = [plan("A", spend=100, revenue=200)]
        findings = detect_findings(plans, Summary(plans))
        self.assertFalse(any("环比" in f.title for f in findings))

    def test_消耗集中度(self):
        plans = [plan("独苗", spend=900, revenue=2000), plan("小兵", spend=100, revenue=300)]
        findings = detect_findings(plans, Summary(plans))
        self.assertTrue(any("集中度" in f.title for f in findings))

    def test_结果按严重程度排序(self):
        plans = [plan("哑火", spend=500, revenue=0, orders=0),
                 plan("主力", spend=1000, revenue=5000)]
        findings = detect_findings(plans, Summary(plans))
        levels = [f.level for f in findings]
        order = {"risk": 0, "warn": 1, "good": 2}
        self.assertEqual(levels, sorted(levels, key=lambda x: order[x]))


class TestActions(unittest.TestCase):
    def test_有烧钱计划时给关停建议(self):
        # 中位数 1800：2000 与 1800 都算高消耗，2000 的 ROI 0.05 落入烧钱象限
        plans = [plan("烧钱", spend=2000, revenue=100),
                 plan("主力", spend=1800, revenue=5000),
                 plan("小兵", spend=100, revenue=300)]
        todo = actions(classify(plans, 2.0), 2.0)
        self.assertTrue(any("关停" in item and "烧钱" in item for item in todo))

    def test_有潜力计划时给放量建议(self):
        plans = [plan("大", spend=1000, revenue=3000), plan("潜力", spend=10, revenue=100)]
        todo = actions(classify(plans, 2.0), 2.0)
        self.assertTrue(any("加预算" in item for item in todo))

    def test_总有素材动作(self):
        plans = [plan("A", spend=100, revenue=300)]
        todo = actions(classify(plans, 2.0), 2.0)
        self.assertTrue(any("素材" in item for item in todo))


class TestMarkdown(unittest.TestCase):
    def _render(self, plans):
        summary = Summary(plans)
        quadrants = classify(plans, 2.0)
        findings = detect_findings(plans, summary)
        return render_markdown(plans, findings, quadrants, summary,
                               day=date(2026, 11, 21), target_roi=2.0)

    def test_三段式结构(self):
        md = self._render([plan("A", spend=100, revenue=300)])
        self.assertIn("# 千川投流日报 · 2026-11-21", md)
        self.assertIn("## 一、今日数据", md)
        self.assertIn("## 二、异常与归因", md)
        self.assertIn("## 三、明日动作", md)

    def test_含计划表格和分层(self):
        md = self._render([plan("A计划", spend=100, revenue=300)])
        self.assertIn("| 计划 | 消耗 |", md)
        self.assertIn("A计划", md)
        self.assertIn("主力计划", md)

    def test_异常带emoji分级(self):
        md = self._render([plan("哑火", spend=500, revenue=0, orders=0)])
        self.assertIn("🔴", md)

    def test_没有计划时的提示(self):
        md = render_markdown([], [], classify([], 2.0), Summary([]), day=date(2026, 11, 21))
        self.assertIn("没有在投计划", md)


if __name__ == "__main__":
    unittest.main()
