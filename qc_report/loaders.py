"""CSV 读取 + 列名兼容。"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import PlanStat

# 计划名是唯一必需列，其余都尽量给别名
ALIASES = {
    "name": ["计划名称", "计划名", "计划", "广告计划", "plan_name", "name"],
    "spend": ["消耗", "总消耗", "花费", "spend", "cost"],
    "revenue": ["成交金额", "直接成交金额", "支付金额", "整体成交金额", "revenue", "gmv"],
    "orders": ["成交订单数", "订单数", "成交单量", "直接成交订单数", "orders"],
    "impressions": ["展示数", "曝光数", "展示次数", "impressions"],
    "clicks": ["点击数", "点击次数", "clicks"],
}


class CsvSchemaError(ValueError):
    """CSV 缺列或数值格式不对。"""


def _num(raw: str) -> Decimal:
    text = (raw or "").strip().replace("¥", "").replace(",", "").replace("元", "").replace("%", "")
    if not text or text in {"-", "--"}:
        return Decimal("0")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise CsvSchemaError(f"数值格式不对：{raw!r}") from exc


def _int(raw: str) -> int:
    return int(_num(raw))


def _pick(header: list[str], aliases: list[str], required: bool = True) -> str | None:
    for alias in aliases:
        if alias in header:
            return alias
    if required:
        raise CsvSchemaError(
            f"缺少必需的列：{aliases[0]}（也接受：{', '.join(aliases[1:])}）\n"
            f"实际读到的列：{', '.join(header)}"
        )
    return None


def load_plans(path: str | Path) -> list[PlanStat]:
    path = Path(path)
    if not path.exists():
        raise CsvSchemaError(f"找不到文件：{path}")

    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = list(reader.fieldnames or [])
        rows = list(reader)

    col = {key: _pick(header, aliases, required=(key in {"name", "spend", "revenue"}))
           for key, aliases in ALIASES.items()}

    plans: list[PlanStat] = []
    for line_no, row in enumerate(rows, start=2):
        try:
            plans.append(PlanStat(
                name=(row.get(col["name"]) or f"未命名计划{line_no}").strip(),
                spend=_num(row.get(col["spend"], "")),
                revenue=_num(row.get(col["revenue"], "")),
                orders=_int(row.get(col["orders"], "")) if col["orders"] else 0,
                impressions=_int(row.get(col["impressions"], "")) if col["impressions"] else 0,
                clicks=_int(row.get(col["clicks"], "")) if col["clicks"] else 0,
            ))
        except (CsvSchemaError, ValueError) as exc:
            raise CsvSchemaError(f"{path.name} 第 {line_no} 行：{exc}") from exc

    # 消耗大的排前面，日报里先看花钱的
    plans.sort(key=lambda p: p.spend, reverse=True)
    return plans
