"""命令行入口：

    python -m qc_report --today examples/plans.csv --yesterday examples/plans_yesterday.csv --out daily.md
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .analysis import actions, classify, detect_findings
from .loaders import CsvSchemaError, load_plans
from .markdown import render_markdown
from .models import Summary


def _json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"无法序列化 {type(value)}")


def _parse_day(raw: str | None) -> date:
    if not raw:
        return date.today()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise SystemExit(f"日期格式不支持：{raw}（用 2026-11-21 这种）")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="qc_report",
        description="千川投流日报：计划数据 CSV 进，分层诊断 + 三段式日报出",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python -m qc_report --today plans.csv --out daily.md
  python -m qc_report --today plans.csv --yesterday plans_yesterday.csv --target-roi 2.5
""",
    )
    parser.add_argument("--today", required=True, help="今日计划数据 CSV")
    parser.add_argument("--yesterday", help="昨日计划数据 CSV（给了才会算环比）")
    parser.add_argument("--out", default="daily.md", help="Markdown 输出路径（默认 daily.md）")
    parser.add_argument("--day", help="日期，默认今天")
    parser.add_argument("--target-roi", type=float, default=2.0, help="目标 ROI，默认 2.0")
    parser.add_argument("--min-spend-alert", type=float, default=200.0,
                        help="花多少钱没出单算异常，默认 200 元")
    parser.add_argument("--json", action="store_true", help="额外打印 JSON 摘要")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    day = _parse_day(args.day)

    try:
        plans = load_plans(args.today)
        yesterday = load_plans(args.yesterday) if args.yesterday else []
    except CsvSchemaError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1

    if not plans:
        print("✗ 今日文件里没有任何计划", file=sys.stderr)
        return 1

    summary = Summary(plans)
    quadrants = classify(plans, args.target_roi)
    yesterday_map = {p.name: p for p in yesterday}
    findings = detect_findings(
        plans, summary,
        target_roi=args.target_roi,
        min_spend_alert=args.min_spend_alert,
        yesterday=yesterday_map or None,
    )

    markdown = render_markdown(plans, findings, quadrants, summary, day=day,
                               target_roi=args.target_roi)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")

    print(f"✓ {day} ｜ 计划 {len(plans)} 个（在投 {summary.active_plans} 个）")
    print(f"  消耗 {summary.spend:,.0f} 元 ｜ 成交 {summary.revenue:,.0f} 元 ｜ "
          f"ROI {summary.roi:.2f} ｜ 每单成本 {summary.cost_per_order:,.0f} 元")
    print("\n  分层：")
    for key, result in quadrants.items():
        if result.plans:
            print(f"    {result.label}（{len(result.plans)} 个，消耗 {result.spend:,.0f} 元）："
                  f"{'、'.join(p.name for p in result.plans[:3])}")
    print("\n  异常：")
    for item in findings:
        mark = {"risk": "✗", "warn": "!", "good": "✓"}.get(item.level, "·")
        print(f"    {mark} {item.title}")
    print("\n  明日动作：")
    for index, item in enumerate(actions(quadrants, args.target_roi), 1):
        print(f"    {index}. {item}")
    print(f"\n✓ 日报已生成：{out_path.resolve()}")

    if args.json:
        payload = {
            "day": day.isoformat(),
            "summary": {
                "spend": float(summary.spend),
                "revenue": float(summary.revenue),
                "roi": round(summary.roi, 4),
                "orders": summary.orders,
                "cost_per_order": round(summary.cost_per_order, 2),
                "active_plans": summary.active_plans,
            },
            "quadrants": {key: [p.name for p in result.plans]
                          for key, result in quadrants.items()},
            "findings": [{"level": f.level, "title": f.title} for f in findings],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default))
    return 0


if __name__ == "__main__":
    sys.exit(main())
