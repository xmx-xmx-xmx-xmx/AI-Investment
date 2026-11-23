"""
策略中枢 —— Python 硬编码核心护栏（防 AI 幻觉）。

核心理念：
  Python 死算数字，LLM 只负责翻译和安抚——绝不反过来。

四条小资金实战纪律：
  1. 阶梯式阈值（非死板 3%）
  2. 增量资金优先（小额或常规定投，指向最有价值的加仓方向）
  3. 长底仓永不卖出（代码锁死）+ 自然稀释策略
  4. 动作冷却期（读飞书交易流水表，3 天内同大类不重复建议大额加仓，小额/QDII限额自动豁免）

用法：
    from src.strategy import judge_from_feishu
    verdict = judge_from_feishu()  →  { overall_verdict, signals, command, ... }
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from src.constants import TARGET_WEIGHTS

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════
# 雷达大类映射：strategy 大类 → 雷达表大类
# ═══════════════════════════════════════════════════════════════

_RADAR_CLASS_MAP = {
    "A股资产": "A股资产",
    "港股资产": "港股资产",
    "美股资产": "美股资产",
    "避险商品": "避险商品",
    "固收资产": "固收资产",
}


def _fetch_radar_signals() -> dict[str, list[str]]:
    """读取雷达表有信号的标的，按资产大类分组。

    Returns:
        {"美股资产": ["🟢 趋势加速: QQQ"], "A股资产": ["🟡 关注: 515080"], ...}
    """
    # 🔥 2026-09-05 P0 改造：本地开发不调飞书 API，返回空 dict
    from src.feishu_client import get_feishu_client_or_none
    client = get_feishu_client_or_none()
    if client is None:
        return {}

    try:
        records = client.list_records("雷达观测表")
        by_class: dict[str, list[str]] = {}
        for r in records:
            cls = r.get("资产大类", "")
            if isinstance(cls, list):
                cls = cls[0] if cls else ""
            cls = str(cls).strip()
            buy = r.get("抄底信号", "")
            chase = r.get("追涨信号", "")
            name = r.get("标的名称", "")
            if not cls or (not buy and not chase):
                continue
            sig = buy or chase
            by_class.setdefault(cls, []).append(f"{sig}: {name}")
        return by_class
    except Exception:
        return {}

# ═══════════════════════════════════════════════════════════════
# 阶梯阈值配置
# ═══════════════════════════════════════════════════════════════

THRESHOLD_STRONG_BUY = -0.10   # < -10%：极度低估，大额买入
THRESHOLD_BUY       = -0.05   # -10% ~ -5%：机会区间，加倍定投
THRESHOLD_HOLD_HIGH =  0.05   # -5% ~ +5%：正常，维持节奏
THRESHOLD_SOFT_WARN =  0.10   # +5% ~ +10%：轻度超配，观望
                               # > +10%：严重超配 → SELL（但标签可覆盖）

COOLDOWN_DAYS = 3  # 冷却期（天）
COOLDOWN_EXEMPT_MAX_AMOUNT = 100.0  # 普通小额定投打卡（<= 100元）自动豁免冷却期
COOLDOWN_QDII_MAX_AMOUNT = 200.0    # 场外QDII/纳指/标普等限额标的（<= 200元）自动豁免冷却期


# ═══════════════════════════════════════════════════════════════
# 信号字典
# ═══════════════════════════════════════════════════════════════

_SIGNAL_META = {
    "TRIGGER_STRONG_BUY": {"label": "🔴 强烈买入", "intensity": "strong",
        "explanation": "极度低估，建议大额买入或开启新仓（如投入 300-500 元）"},
    "TRIGGER_BUY":       {"label": "🟡 加倍定投", "intensity": "normal",
        "explanation": "机会区间，建议将日常定投金额翻倍（如从 100→200 元）"},
    "HOLD_AND_WAIT":     {"label": "✅ 维持节奏", "intensity": "mild",
        "explanation": "在正常波动范围内，维持现有小额定投节奏"},
    "TRIGGER_SELL":      {"label": "🔺 建议止盈", "intensity": "strong",
        "explanation": "严重超配，建议停止定投、适度止盈（受标签约束）"},
}


# ═══════════════════════════════════════════════════════════════
# 1. 阶梯阈值判定
# ═══════════════════════════════════════════════════════════════

def _determine_signal(deviation: float) -> str:
    """阶梯阈值——纯数学，不给 LLM 留余地。"""
    if deviation < THRESHOLD_STRONG_BUY:
        return "TRIGGER_STRONG_BUY"
    if deviation < THRESHOLD_BUY:
        return "TRIGGER_BUY"
    if deviation <= THRESHOLD_HOLD_HIGH:
        return "HOLD_AND_WAIT"
    if deviation <= THRESHOLD_SOFT_WARN:
        return "HOLD_AND_WAIT"
    return "TRIGGER_SELL"


# ═══════════════════════════════════════════════════════════════
# 2. 长底仓永不卖出 + 自然稀释策略
# ═══════════════════════════════════════════════════════════════

def _apply_long_bottom_override(
    signal: str,
    tags: list[str],
    deviation_pct: str,
    name: str,
    asset_class: str,
) -> tuple[str, str | None]:
    """长底仓永不卖出——代码锁死，LLM 无法推翻。

    极端不平衡处理：
      如果该大类标记了长底仓且正偏离严重（如固收 +50%），
      不卖出，改为 HOLD + 自然稀释提示：
      「用每月新增的 100-200 元只投到低配大类，不再往这里加钱，等别的慢慢追上来」
    """
    if "长期底仓" not in tags:
        return signal, None

    # BUY 类信号不变——长底仓在低配时可以也建议加仓
    if signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
        return signal, (
            f"🛡️「{name}」长期底仓，当前处于低配/低估区间，可以逢低买入"
        )

    # SELL → HOLD：长底仓不卖，永远不卖
    if signal == "TRIGGER_SELL":
        _ = deviation_pct  # 保留调用上下文接口语义（便于未来在提示语中动态展示超配百分点）
        return "HOLD_AND_WAIT", (
            f"🛡️长底仓锁定，不卖。自然稀释：不再往{asset_class}投钱，"
            f"后续新增定投资金全部投向低配大类即可。"
        )

    return signal, None


# ═══════════════════════════════════════════════════════════════
# 2.5 防飞刀拦截（右侧交易保护）
# ═══════════════════════════════════════════════════════════════

def _apply_left_side_intercept(
    signal: str,
    tags: list[str],
    trend: str,
    name: str,
) -> tuple[str, str | None]:
    """防飞刀：自动趋势检测（替代手动标签）。

    读取 price_updater 写入的「趋势」字段：
    - "左侧下跌" → 拦截所有买入信号，等待右侧企稳
    - "右侧企稳" → 解除拦截，允许正常买入，并提示可以右侧入场
    - "横盘震荡" / ""  → 不拦截，按正常信号执行

    趋势由 price_updater 每天自动更新，无需手动维护标签。
    """
    if trend != "左侧下跌":
        if trend == "右侧企稳":
            # 刚解除下跌趋势，提示可以入场
            if signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
                return signal, (
                    f"✅「{name}」短期趋势已企稳（连续上涨），右侧入场信号出现，可以按计划买入"
                )
        return signal, None

    # 左侧下跌：拦截买入
    if signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
        return "HOLD_AND_WAIT", (
            f"🛑「{name}」当前处于下跌通道（5日趋势为左侧下跌），"
            f"虽然偏离度触发买入信号，但自动拦截以保护本金。"
            f"等待趋势转为「右侧企稳」后自动解除拦截。"
        )

    return signal, None


# ═══════════════════════════════════════════════════════════════
# 3. 冷却期检查 —— 读飞书交易流水表（无状态运行）
# ═══════════════════════════════════════════════════════════════

def _check_cooldown(client, asset_class: str) -> str | None:
    """从飞书交易流水表检查该大类最近是否真实买入过。

    无状态运行——每次从飞书直接查，不依赖本地文件。
    GitHub Actions 上照常工作。
    """
    if client is None:
        return None

    try:
        records = client.list_records("交易流水表")
    except Exception as e:
        logger.warning("冷却期检查失败（飞书不可用），跳过: %s", e)
        return None

    tz_cn = timezone(timedelta(hours=8))
    today = datetime.now(tz_cn)
    recent_buys = []

    from src.classification import infer_asset_class as _infer_cls

    def _one(v):
        """飞书单选/文本字段可能是 list，统一取首值。"""
        if isinstance(v, list):
            return str(v[0]) if v else ""
        return str(v or "")

    for rec in records:
        # 🔥 2026-09-17：只统计「已确认完成」的交易。
        # pending 行尚未落到净值，不应产生冷却期。
        if _one(rec.get("状态")) != "completed":
            continue

        direction = _one(rec.get("买卖方向"))

        # ── 判断本条记录是否构成"该大类的买入" ──
        # buy     → 本标的
        # convert → 转入标的（D3：转入腿计入冷却，防止用"转换"绕过冷却）
        if direction == "buy":
            target_name = _one(rec.get("产品名称"))
        elif direction == "convert":
            target_name = _one(rec.get("转入标的"))
            if not target_name:
                continue
        else:
            continue

        # 大类匹配：流水表「资产大类」列历史上从未被写入（全空），
        # 旧逻辑因此永远命中不了 → 冷却期从未生效。改为按 代码/名称 现算。
        cls = _one(rec.get("资产大类")) or _infer_cls(_one(rec.get("标的代码")), target_name)
        if cls != asset_class:
            continue

        # 时间检查
        trade_time_str = rec.get("交易时间")
        if not trade_time_str:
            continue
        try:
            if isinstance(trade_time_str, str):
                trade_time = datetime.fromisoformat(trade_time_str)
            elif isinstance(trade_time_str, (int, float)):
                _ts = float(trade_time_str)
                if _ts > 1e12:      # 毫秒 → 秒
                    _ts /= 1000
                trade_time = datetime.fromtimestamp(_ts, tz=tz_cn)
            else:
                continue
        except (ValueError, OSError):
            continue

        days_diff = (today - trade_time.astimezone(tz_cn)).days
        if days_diff <= COOLDOWN_DAYS:
            try:
                amt = float(rec.get("交易金额") or 0)
            except (ValueError, TypeError):
                amt = 0.0

            # ── 冷却期豁免机制（2026-11-07）：小额打卡与 QDII 限额豁免 ──
            # 1. 场外 QDII（如纳指、标普）额度稀缺限购严重（每日限额 10~100 元），
            #    只要单笔金额 <= COOLDOWN_QDII_MAX_AMOUNT (200元) 一律豁免冷却，防止阻断连续抢额度。
            # 2. 普通资产若单笔 <= COOLDOWN_EXEMPT_MAX_AMOUNT (100元)，视作零钱/碎片定投，亦豁免冷却。
            # 3. 只有单笔较大（>100元普通，或 >200元 QDII）的正常买入，才触发 3 天冷却节流。
            is_qdii = any(kw in target_name for kw in ("QDII", "纳斯达克", "纳指", "标普", "全球", "海外"))
            if direction == "buy":
                if is_qdii and amt <= COOLDOWN_QDII_MAX_AMOUNT:
                    logger.debug("标的「%s」为 QDII 且金额 ¥%.1f <= %.1f，豁免冷却期", target_name, amt, COOLDOWN_QDII_MAX_AMOUNT)
                    continue
                if amt <= COOLDOWN_EXEMPT_MAX_AMOUNT:
                    logger.debug("标的「%s」金额 ¥%.1f <= %.1f，豁免冷却期", target_name, amt, COOLDOWN_EXEMPT_MAX_AMOUNT)
                    continue

            recent_buys.append({
                "product": target_name or "未知",
                "amount": round(amt, 2),
                "days_ago": days_diff,
            })

    if recent_buys:
        b = recent_buys[0]
        return (
            f"⏳ 冷却期：{b['days_ago']} 天前刚买入「{b['product']}」"
            f"（¥{b['amount']}），同大类建议至少间隔 {COOLDOWN_DAYS} 天再加仓"
        )

    return None


# ═══════════════════════════════════════════════════════════════
# 4. 核心判定引擎
# ═══════════════════════════════════════════════════════════════


def _st_get_rate(currency: str | None) -> float:
    """获取汇率 → CNY，失败时降级为 1.0。"""
    if not currency or currency == "CNY":
        return 1.0
    from src import market_data as _md
    rate = _md.fetch_exchange_rate(currency)
    return rate if rate is not None else 1.0


def _st_collect_rates(portfolio: list[dict]) -> dict[str, float]:
    """扫描持仓非 CNY 币种，抓取汇率快照。"""
    rates: dict[str, float] = {}
    for p in portfolio:
        cur = p.get("currency", "CNY") or "CNY"
        if cur != "CNY" and cur not in rates:
            r = _st_get_rate(cur)
            rates[cur] = r
    if rates:
        rates["CNY"] = 1.0
    return rates


def judge(portfolio: list[dict], client=None) -> dict:
    """策略中枢主函数。

    Args:
        portfolio: 来自 advisor.load_portfolio() 的持仓列表
        client: 可选的 FeishuClient 实例（用于冷却期查询）

    Returns:
        {
            overall_verdict, priority_target, signals, command, psyche_facts
        }
    """
    # ── 1. 汇总大类市值 ──
    total_value = 0.0
    class_data: dict[str, dict[str, Any]] = {}

    for p in portfolio:
        mv_original = float(p.get("shares", 0)) * float(p.get("latest_price", 0))
        rate = _st_get_rate(p.get("currency", "CNY"))
        mv = mv_original * rate
        total_value += mv
        cls = p.get("asset_class", "未知")
        if cls not in class_data:
            class_data[cls] = {"market_value": 0.0, "positions": []}
        class_data[cls]["market_value"] += mv
        class_data[cls]["positions"].append(p)

    total_value = max(total_value, 0.01)

    # ── 2. 逐大类判定 ──
    signals = []
    has_action = False
    most_negative_class = None
    most_negative_dev = 0.0

    for cls, target_weight in TARGET_WEIGHTS.items():
        data = class_data.get(cls, {"market_value": 0.0, "positions": []})
        actual_weight = data["market_value"] / total_value
        deviation = actual_weight - target_weight
        deviation_pct_str = f"{deviation * 100:+.1f}%"

        # 阶梯阈值判定
        signal = _determine_signal(deviation)

        # 对该大类下的标的逐条检查长底仓标签 + 左侧观望拦截
        overrides = []
        effective_signal = signal
        any_position_free_to_buy = False  # 是否有任何仓位未被锁定

        for pos in data["positions"]:
            pos_tags = pos.get("tags", [])
            pos_name = pos.get("name", "")
            pos_free = True  # 这个仓位是否可以自由买入

            # 长底仓覆盖
            pos_sig, msg = _apply_long_bottom_override(
                signal, pos_tags, deviation_pct_str, pos_name, cls,
            )
            if msg:
                overrides.append(msg)
            # SELL → HOLD：长底仓不卖，且该仓位不参与自由买入判断
            if signal == "TRIGGER_SELL" and pos_sig == "HOLD_AND_WAIT":
                pos_free = False
            if signal == "TRIGGER_SELL" and pos_sig != "HOLD_AND_WAIT":
                any_position_free_to_buy = True  # 存在可以卖出的，保持 SELL

            # 防飞刀：自动趋势检测（price_updater 每天写入「趋势」字段）
            # 长底仓不拦截（已在 _apply_long_bottom_override 中处理）
            if "长期底仓" not in pos_tags and pos_sig in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
                pos_trend = pos.get("trend", "")
                inter_sig, inter_msg = _apply_left_side_intercept(
                    pos_sig, pos_tags, pos_trend, pos_name,
                )
                if inter_msg:
                    overrides.append(inter_msg)
                if inter_sig == "HOLD_AND_WAIT":
                    pos_free = False  # 被拦截了，这个仓位不能买

            if pos_free and pos_sig in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY", "TRIGGER_SELL"):
                any_position_free_to_buy = True

        # 整类降级：只有当该类所有仓位都被锁定、且没有任何一个可以自由行动时，才降为 HOLD
        if signal in ("TRIGGER_SELL", "TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
            if not any_position_free_to_buy and len(data["positions"]) > 0:
                effective_signal = "HOLD_AND_WAIT"

        # ── 时机闸门：偏离是水位，趋势才是时机 ──
        timing_msg = None
        left_count = sum(1 for p in data["positions"] if p.get("trend") == "左侧下跌")
        right_count = sum(1 for p in data["positions"] if p.get("trend") == "右侧企稳")
        total_with_trend = left_count + right_count + sum(
            1 for p in data["positions"] if p.get("trend") in ("横盘震荡", "")
        )
        if effective_signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
            # 检查该大类持仓的趋势：如果多数在左侧下跌，拦截买入
            # 如果有趋势数据，且大多数在左侧 → 降级
            if total_with_trend > 0 and left_count > right_count:
                effective_signal = "HOLD_AND_WAIT"
                timing_msg = f"⏸️偏离到位但趋势左侧，等企稳再动手（{left_count}只左侧/{total_with_trend}只）"
            elif right_count > 0:
                timing_msg = f"✅趋势右侧企稳（{right_count}只），偏离+趋势双确认"

        # ── 雷达联动：同大类有信号时加分 ──
        radar_signals = _fetch_radar_signals()
        radar_cls = _RADAR_CLASS_MAP.get(cls, cls)
        radar_hits = radar_signals.get(radar_cls, [])
        if radar_hits and effective_signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY", "HOLD_AND_WAIT"):
            radar_line = "🔭雷达同步：" + "、".join(radar_hits[:2])
            if timing_msg:
                timing_msg = timing_msg + " | " + radar_line
            else:
                timing_msg = radar_line

        # 冷却期检查（从飞书交易流水表读真实买入记录）
        cooldown_msg = None
        if effective_signal in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
            cooldown_msg = _check_cooldown(client, cls)

        # 信号元数据
        meta = _SIGNAL_META.get(effective_signal, _SIGNAL_META["HOLD_AND_WAIT"])

        signals.append({
            "asset_class":  cls,
            "target_weight": f"{target_weight * 100:.0f}%",
            "actual_weight": f"{actual_weight * 100:.2f}%",
            "deviation":     round(deviation, 6),
            "deviation_pct": deviation_pct_str,
            "market_value":  round(data["market_value"], 2),
            "signal":        effective_signal,
            "signal_label":  meta["label"],
            "explanation":   meta["explanation"],
            "intensity":     meta["intensity"],
            "cooldown_status": cooldown_msg,
            "override":      (
                (" | ".join(overrides) if overrides else "")
                + ((" | " + timing_msg) if timing_msg and overrides else (timing_msg or ""))
            ) or None,
            "timing":         timing_msg,
            "raw_signal":     signal,
            "left_count":     left_count,
            "right_count":    right_count,
            "total_with_trend": total_with_trend,
            "positions": [
                {
                    "name": p.get("name", ""),
                    "code": p.get("code", ""),
                    "shares": p.get("shares", 0),
                    "latest_price": p.get("latest_price", 0),
                    "market_value": round(
                        p.get("shares", 0) * p.get("latest_price", 0)
                        * _st_get_rate(p.get("currency", "CNY")), 2
                    ),
                    "tags": p.get("tags", []),
                }
                for p in data["positions"]
            ],
        })

        # 全局状态
        if effective_signal in ("TRIGGER_STRONG_BUY", "TRIGGER_BUY", "TRIGGER_SELL"):
            has_action = True
        if deviation < most_negative_dev:
            most_negative_dev = deviation
            most_negative_class = cls

    # ── 3. 全局判定 ──
    overall = "ACT" if has_action else "HOLD"

    # ── 4. 增量资金优先（进化3：若被左侧防飞刀拦截则明确提示先忍住不加仓，消除上下打架）──
    priority_line = ""
    if most_negative_class and most_negative_dev < THRESHOLD_BUY:
        most_neg_sig_obj = next(
            (s for s in signals if s["asset_class"] == most_negative_class), None
        )
        is_left_intercepted = bool(
            most_neg_sig_obj
            and (
                "趋势左侧" in str(most_neg_sig_obj.get("timing") or "")
                or "左侧下跌" in str(most_neg_sig_obj.get("override") or "")
                or (
                    most_neg_sig_obj.get("raw_signal") in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY")
                    and most_neg_sig_obj.get("signal") == "HOLD_AND_WAIT"
                    and int(most_neg_sig_obj.get("left_count") or 0) > 0
                )
            )
        )
        if is_left_intercepted:
            priority_line = (
                f"【增量资金候补方向】目前「{most_negative_class}」最缺仓"
                f"（{most_negative_dev * 100:+.1f}%），但仍在下跌通道中（左侧防飞刀拦截），"
                f"先忍住不加仓，等止跌企稳后再把新增资金投进去。"
            )
        else:
            priority_line = (
                f"【增量资金优先方向】负偏离最大的是「{most_negative_class}」"
                f"（{most_negative_dev * 100:+.1f}%），"
                f"建议将本期新增定投资金优先投向该大类。"
            )

    # ── 5. 组装仓位健康报告（只做偏离度展示，不给买入/卖出指令）──
    parts = ["**仓位健康报告**"]
    for s in signals:
        dev = s["deviation_pct"]
        cls_name = s["asset_class"]
        target = s["target_weight"]
        actual = s["actual_weight"]
        if float(dev.replace("%","").replace("+","")) > 5:
            status = "⚠️ 超配"
        elif float(dev.replace("%","").replace("+","")) < -5:
            status = "🔻 低配"
        else:
            status = "✅ 正常"
        parts.append(f"· {cls_name}：目标{target}　实际{actual}　偏离{dev}　{status}")
    if priority_line:
        parts.append(priority_line)

    health_report = "\n".join(parts)

    # ── 6. 心理防御数据 ──
    psyche_facts = (
        "当前投入均为绝对闲钱，不影响日常生活质量。"
        "所有投资均无杠杆、无借贷。"
        "历史偏离度回归周期平均为 2-3 个月。"
        "纪律执行的历史胜率高于情绪化操作。"
    )

    return {
        "overall_verdict":   overall,
        "priority_target":    most_negative_class,
        "priority_deviation": round(most_negative_dev, 4),
        "signals":            signals,
        "health_report":      health_report,
        "psyche_facts":       psyche_facts,
        "total_value":        round(total_value, 2),
        "exchange_rates":     _st_collect_rates(portfolio),
    }


# ═══════════════════════════════════════════════════════════════
# 便捷入口
# ═══════════════════════════════════════════════════════════════

def _build_degraded_verdict() -> dict:
    """当飞书底仓数据同步失败/为空时，返回安全降级的 HOLD 判定结果。
    严禁将空列表当作 0.01 元总市值去触发 -45% 虚假低配信号。
    """
    return {
        "overall_verdict": "HOLD",
        "priority_target": None,
        "priority_deviation": 0.0,
        "signals": [],
        "health_report": "**仓位健康报告**\n· ⚠️ 底仓数据网络同步超时，本次暂跳过大类偏离判定，按纪律维持观望。",
        "psyche_facts": (
            "当前投入均为绝对闲钱，不影响日常生活质量。"
            "所有投资均无杠杆、无借贷。"
            "历史偏离度回归周期平均为 2-3 个月。"
            "纪律执行的历史胜率高于情绪化操作。"
        ),
        "total_value": 0.0,
        "exchange_rates": {},
        "degraded": True,
    }


def judge_from_feishu(client=None, portfolio: list[dict] | None = None) -> dict:
    """从飞书底仓表读取持仓 → 运行策略判定。

    🔥 2026-09-05 P0 改造：本地开发不再自动建 FeishuClient()。
       caller 必须显式传入 client（或传 None 让本地直接报错，避免污染真表）。
    🔥 2026-11-10 加固：支持直接复用已加载的 portfolio，并对空持仓触发熔断保护，
       防止网络抖动导致计算 ¥0.01 总市值与 -45% 虚假调仓信号。
    """
    if client is None:
        # 🔥 2026-09-05 P0：本地开发不隐式建 client，避免污染真飞书表
        from src.env import is_production
        if not is_production():
            if portfolio is not None:
                return judge(portfolio, client=None) if portfolio else _build_degraded_verdict()
            raise RuntimeError(
                "judge_from_feishu() 本地开发必须显式传入 mock client, "
                "禁止隐式建 FeishuClient(). 参考 CLAUDE.md 1.1 节."
            )
        from src.feishu_client import FeishuClient
        client = FeishuClient()

    if portfolio is None:
        from src.advisor import load_portfolio
        portfolio = load_portfolio(client)

    if not portfolio:
        logger.warning("judge_from_feishu: 底仓数据为空，触发空仓熔断保护，跳过偏离度计算")
        return _build_degraded_verdict()

    return judge(portfolio, client=client)
