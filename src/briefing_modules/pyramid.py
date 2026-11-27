"""金字塔结构动作卡模块（#31 "不动日"卡片金字塔重构 / 体验降噪与闲暇优化）。

设计目标：
1. 顶层（3秒扫视区）：
   - 核心指令（红绿灯：绿色=维持观望 / 橙色=有操作信号 / 红色=紧急风控）
   - 一句话定心丸（数据驱动归因：为什么今天完全不用动，固收压舱石+偏离安全+底仓奔跑）
   - 核心底线阈值（行动警戒线：距再平衡还差多少、距逢跌低吸还差多少、VIX安全垫）
2. 中层（选做区）：
   - 闲暇轻度优化建议（若今日刚好有空打理，最推荐的 1~2 项优化：增量打卡以买代卖拉平仓位、观察仓/碎屑归并；没空直接忽略）
3. 底层（结构化数据）：
   - 结合 compact 模式，平淡日折叠收敛次要指标，强信号日深度展开。
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# 资产大类简称映射
_ASSET_SHORT = {
    "固收资产": "固收",
    "美股资产": "美股",
    "A股资产": "A股",
    "港股资产": "港股",
    "避险商品": "避险商品",
}


def _short_name(cls_name: str) -> str:
    """归一大类名称为简短表达。"""
    return _ASSET_SHORT.get(cls_name, cls_name)


def _extract_vix_val(vix_text_or_val: Any) -> Optional[float]:
    """从文本或数值提取 VIX 浮点值。"""
    if vix_text_or_val is None:
        return None
    if isinstance(vix_text_or_val, (int, float)):
        return float(vix_text_or_val)
    if isinstance(vix_text_or_val, dict):
        v = vix_text_or_val.get("vix")
        if v is not None:
            try:
                return float(v)
            except (ValueError, TypeError):
                pass
    if isinstance(vix_text_or_val, str):
        m = re.search(r"VIX[^\d]*?(\d+(?:\.\d+)?)", vix_text_or_val, re.IGNORECASE)
        if not m:
            m = re.match(r"^\s*(\d+(?:\.\d+)?)", vix_text_or_val)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def build_reassurance_sentence(
    verdict: Optional[Dict[str, Any]] = None,
    portfolio: Optional[List[Dict[str, Any]]] = None,
    vix_val: Optional[Any] = None,
    has_action: bool = False,
) -> str:
    """生成「一句话定心丸」：基于硬数据归因，解答'为什么今天彻底不用操作'。"""
    vix = _extract_vix_val(vix_val)

    # 1. 扫描大类偏离度与固收占比
    signals = (verdict.get("signals") if verdict else []) or []
    max_dev = 0.0
    max_cls = ""
    bond_actual_pct = 0.0

    for s in signals:
        cls_name = s.get("asset_class", "")
        dev_str = str(s.get("deviation_pct", "0%")).replace("%", "").replace("+", "")
        act_str = str(s.get("actual_weight", "0%")).replace("%", "")
        try:
            dev = float(dev_str)
            act = float(act_str)
            if "固收" in cls_name:
                bond_actual_pct = act
            if abs(dev) > abs(max_dev):
                max_dev = dev
                max_cls = cls_name
        except (ValueError, TypeError):
            continue

    # 若未从 signals 中拿到固收占比，尝试从 portfolio 现算
    if bond_actual_pct <= 0 and portfolio:
        total_mv = 0.0
        bond_mv = 0.0
        for p in portfolio:
            cls_raw = p.get("asset_class") or p.get("资产大类") or ""
            if isinstance(cls_raw, list) and cls_raw:
                cls_raw = cls_raw[0]
            shares = float(p.get("shares") or p.get("持仓份额") or 0)
            price = float(p.get("latest_price") or p.get("现价") or p.get("cost") or p.get("成本均价") or 0)
            mv = shares * price
            total_mv += mv
            if "固收" in str(cls_raw):
                bond_mv += mv
        if total_mv > 0:
            bond_actual_pct = (bond_mv / total_mv) * 100.0

    # 2. VIX 状态表述
    vix_text = ""
    if vix is not None and vix > 0:
        if vix < 20.0:
            vix_text = f"，VIX={vix:.1f} 市场很平静"
        elif vix < 25.0:
            vix_text = f"，VIX={vix:.1f} 市场情绪温和"
        else:
            vix_text = f"，VIX={vix:.1f} 市场略有波动（守住底仓不盲目追高）"

    # 3. 固收压舱石状态
    bond_text = ""
    if bond_actual_pct >= 40.0:
        bond_text = f"债基固收底盘占了 {bond_actual_pct:.0f}% 稳稳收息"
    elif bond_actual_pct > 0:
        bond_text = f"债基固收占了 {bond_actual_pct:.0f}%"

    # 4. 偏离度状态
    if abs(max_dev) < 3.0:
        if max_cls:
            dev_text = f"各大类偏离都很小（最大的{_short_name(max_cls)}才微偏 {max_dev:+.1f}%，离 ±3% 再平衡线还远）"
        else:
            dev_text = "各大类偏离度都在安全线以内"
        lead = "组合底盘很稳"
    else:
        dev_text = f"{_short_name(max_cls)} 偏离 {max_dev:+.1f}%（系统持续跟踪中）"
        lead = "偏离度在可控范围"

    parts = []
    if bond_text:
        parts.append(bond_text)
    parts.append(dev_text)

    summary_core = "，".join(parts)
    if has_action:
        return f"🛡️ **纪律指引**：{lead}（{summary_core}{vix_text}），按纪律执行调仓，见好就收或低位补齐，锁死利润并控好风险。"
    return f"🛡️ **安心定心丸**：{lead}（{summary_core}{vix_text}），美股核心宽基底仓放着让利润跑就行，今天完全不用动。"


def generate_ai_reassurance(
    verdict: Optional[Dict[str, Any]] = None,
    portfolio: Optional[List[Dict[str, Any]]] = None,
    vix_val: Optional[Any] = None,
    has_action: bool = False,
) -> str:
    """用多源大模型（Gemini / DeepSeek / SiliconFlow 三级防出错）动态润色大白话定心丸。

    安全机制：
    1. 纯本地开发环境（is_dev）或测试环境直接返回 Python 确定性大白话模板（Token 消耗=0 铁律）；
    2. 严格 Prompt 约束：严禁自创未提及的代码/基金，严禁出现'工作'字眼；
    3. 任何异常、超时或空响应，自动无缝回退到本地确定性模板，绝不开天窗。
    """
    fallback_text = build_reassurance_sentence(
        verdict=verdict, portfolio=portfolio, vix_val=vix_val, has_action=has_action
    )

    from src.env import is_dev
    if is_dev():
        return fallback_text

    try:
        from src.llm import chat_completion_with_fallback

        # 整理客观数据事实
        signals = (verdict.get("signals") if verdict else []) or []
        max_dev = 0.0
        max_cls = "美股资产"
        bond_actual_pct = 55.0
        for s in signals:
            cls_name = s.get("asset_class", "")
            dev_str = str(s.get("deviation_pct", "0%")).replace("%", "").replace("+", "")
            act_str = str(s.get("actual_weight", "0%")).replace("%", "")
            try:
                dev = float(dev_str)
                act = float(act_str)
                if "固收" in cls_name:
                    bond_actual_pct = act
                if abs(dev) > abs(max_dev):
                    max_dev = dev
                    max_cls = cls_name
            except (ValueError, TypeError):
                continue

        vix = _extract_vix_val(vix_val)
        if vix is not None and vix >= 25.0:
            vix_desc = f"VIX={vix:.1f} 处于恐慌警戒区间，需管住手防飞刀"
        elif vix is not None and vix > 0:
            vix_desc = f"VIX={vix:.1f} 处于安全区间"
        else:
            vix_desc = "市场情绪平稳"

        if abs(max_dev) <= 3.0:
            dev_desc = f"各大类偏离很小，最大微偏 {_short_name(max_cls)} {max_dev:+.1f}%"
        else:
            dev_desc = f"当前最大偏离为 {_short_name(max_cls)} {max_dev:+.1f}%（靠增量资金慢慢拉平即可，不动存量底仓）"

        prompt = (
            f"你是一位接地气的投资搭子。根据以下客观确凿数据，写一句话大白话定心丸（30-60字）：\n"
            f"【今日状态】{'有纪律参考信号，按纪律关注再平衡机会' if has_action else '全天无需操作，维持观望'}\n"
            f"【组合底盘】债基固收占 {bond_actual_pct:.0f}% 稳稳收息\n"
            f"【偏离情况】{dev_desc}\n"
            f"【情绪指数】{vix_desc}\n"
            f"【严格约束】严禁自创未提及的买卖标的；严禁虚构'今天已经调了仓'等未发生的交易；严禁出现'工作'二字；语气亲切自然，让投资者安心放平。\n"
            f"请直接输出这句话正文，不要任何前缀。"
        )

        content, provider = chat_completion_with_fallback(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.6,
            thinking=False,
        )
        if content and len(content) >= 10:
            clean = content.strip().replace("工作", "").replace("安心忙工作", "安心放平")
            prefix = "🛡️ **纪律指引**：" if has_action else "🛡️ **安心定心丸**："
            return f"{prefix}{clean}"
    except Exception as e:
        logger.debug("AI 动态定心丸调用跳过，使用本地模板: %s", e)

    return fallback_text


def build_action_thresholds(
    verdict: Optional[Dict[str, Any]] = None,
    portfolio: Optional[List[Dict[str, Any]]] = None,
    vix_val: Optional[Any] = None,
) -> List[str]:
    """生成「核心底线阈值」：量化展示距离下一次动作的触发线与剩余距离。"""
    vix = _extract_vix_val(vix_val)
    thresholds: List[str] = []

    # 1. 再平衡底线（离触发 ±3.0% 最近的大类）
    signals = (verdict.get("signals") if verdict else []) or []
    candidate_cls = None
    candidate_dev = 0.0
    for s in signals:
        cls_name = s.get("asset_class", "")
        dev_str = str(s.get("deviation_pct", "0%")).replace("%", "").replace("+", "")
        try:
            dev = float(dev_str)
            if abs(dev) > abs(candidate_dev):
                candidate_dev = dev
                candidate_cls = cls_name
        except (ValueError, TypeError):
            continue

    if candidate_cls:
        short_c = _short_name(candidate_cls)
        # 目标是 ±3.0% 再平衡线
        if candidate_dev >= 0:
            dist = 3.0 - candidate_dev
            if dist > 0:
                thresholds.append(f"再平衡线：{short_c} 当前微偏 {candidate_dev:+.1f}%（还得再涨 +{dist:.1f}% 才会叫你止盈调仓）")
            else:
                thresholds.append(f"再平衡线：{short_c} 偏离 {candidate_dev:+.1f}%（已进入 ±3.0% 止盈再平衡区间）")
        else:
            dist = -3.0 - candidate_dev  # e.g. -3.0 - (-1.8) = -1.2
            if dist < 0:
                thresholds.append(f"再平衡线：{short_c} 当前微偏 {candidate_dev:+.1f}%（还得再跌 {dist:.1f}% 才会叫你补仓）")
            else:
                thresholds.append(f"再平衡线：{short_c} 偏离 {candidate_dev:+.1f}%（已进入负偏离补仓区间）")
    else:
        thresholds.append("再平衡线：各大类离 ±3.0% 调仓线都还很远，空间充裕")

    # 2. 逢跌低吸线 / 抄底进度条（进化2：若存在低配大类被左侧防飞刀拦截，直接展示客观下跌通道计数）
    left_blocked_sig = None
    for s in signals:
        timing_str = str(s.get("timing") or "")
        left_c = int(s.get("left_count") or 0)
        if "趋势左侧" in timing_str or (left_c > 0 and s.get("raw_signal") in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY")):
            left_blocked_sig = s
            break

    if left_blocked_sig:
        b_cls = _short_name(left_blocked_sig.get("asset_class", ""))
        b_dev = left_blocked_sig.get("deviation_pct", "")
        l_cnt = int(left_blocked_sig.get("left_count") or 0)
        r_cnt = int(left_blocked_sig.get("right_count") or 0)
        t_cnt = int(left_blocked_sig.get("total_with_trend") or l_cnt)
        thresholds.append(
            f"低吸买点（抄底进度）：{b_cls} 欠配 {b_dev}，但持仓 {l_cnt}/{t_cnt} 只仍在 5 日下跌通道（{r_cnt} 只企稳）；"
            f"需多数走出连续止跌回升才解除左侧拦截"
        )
    else:
        thresholds.append("低吸买点：核心宽基（A500/标普）单日跌破 -2.0% 才会考虑抄底加仓，目前波动正常不用理会")

    # 3. 恐慌风控线与 VIX 赔率刻度（进化2：无伪安慰，仅客观标注赔率刻度）
    if vix is not None and vix > 0:
        cushion = 25.0 - vix
        if cushion > 0:
            if vix >= 20.0:
                thresholds.append(
                    f"恐慌风控：当前 VIX={vix:.1f}（飙到 25.0 才会触发防守，还有 {cushion:.1f} 点安全垫；赔率刻度 1.5x 温和放大）"
                )
            else:
                thresholds.append(
                    f"恐慌风控：当前 VIX={vix:.1f}（飙到 25.0 才会触发防守，还有 {cushion:.1f} 点安全垫）"
                )
        else:
            if vix >= 30.0:
                thresholds.append(
                    f"恐慌风控：当前 VIX={vix:.1f}（已进入警戒区间，执行防御纪律防飞刀；赔率刻度 2.0x 极高赔率，待企稳后优先打满 QDII 每日限额）"
                )
            else:
                thresholds.append(
                    f"恐慌风控：当前 VIX={vix:.1f}（已进入警戒区间，执行防御纪律防飞刀；赔率刻度 1.5x，待企稳后可适度加码定投）"
                )
    else:
        thresholds.append("恐慌风控：市场情绪平稳，离 25.0 恐慌警戒线还很远")

    # 4. 单只浮盈止盈线（扫描持仓最高浮盈）
    if portfolio:
        best_p = None
        best_rate = -999.0
        for p in portfolio:
            rate = p.get("profit_rate")
            if rate is None:
                cost = float(p.get("cost") or p.get("成本均价") or 0)
                latest = float(p.get("latest_price") or p.get("现价") or 0)
                if cost > 0 and latest > 0:
                    rate = (latest - cost) / cost
            if rate is not None:
                try:
                    r_val = float(rate)
                    r_pct = r_val * 100 if -1.0 < r_val < 2.0 else r_val
                    if r_pct > best_rate:
                        best_rate = r_pct
                        best_p = p
                except (ValueError, TypeError):
                    pass

        if best_p and best_rate > 0:
            p_name = best_p.get("name") or best_p.get("标的名称") or "持仓标的"
            p_name_short = p_name[:16]
            dist_tp = 15.0 - best_rate
            if dist_tp > 0:
                thresholds.append(f"单只止盈：{p_name_short} 浮盈 +{best_rate:.1f}%（涨到 +15% 才会提醒落袋，还差 +{dist_tp:.1f}%）")
            else:
                thresholds.append(f"单只止盈：{p_name_short} 浮盈 +{best_rate:.1f}%（已达 +15% 止盈警戒线）")

    return thresholds[:3]


def build_idle_optimization_tips(
    portfolio: Optional[List[Dict[str, Any]]] = None,
    verdict: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """生成「闲暇轻度优化建议」：若今日刚好有空打理，最推荐的 1~2 项微调操作；没空直接忽略。"""
    tips: List[str] = []

    # 1. 扫描是否有观察仓或碎屑仓位需要清理/合并
    if portfolio:
        obs_items = []
        tiny_items = []
        for p in portfolio:
            tags = p.get("tags") or p.get("标签") or []
            if isinstance(tags, str):
                tags = [tags]
            name = p.get("name") or p.get("标的名称") or ""
            shares = float(p.get("shares") or p.get("持仓份额") or 0)
            price = float(p.get("latest_price") or p.get("现价") or p.get("cost") or p.get("成本均价") or 0)
            mv = shares * price

            if any("观察" in str(t) for t in tags):
                obs_items.append((name, mv))
            elif 0 < mv < 500:
                tiny_items.append((name, mv))

        if obs_items:
            target_name, target_mv = obs_items[0]
            mv_str = f"约 ¥{target_mv:,.0f}" if target_mv > 0 else "小额"
            tips.append(
                f"**观察仓杂草清理**：手里的「{target_name[:16]}」（{mv_str}）属于高波动的非核心仓位，如果有空且遇到反弹，建议直接转入标普/纳指宽基底仓，给组合瘦身省心。"
            )
        elif tiny_items:
            target_name, target_mv = tiny_items[0]
            tips.append(
                f"**碎片仓位归并**：标的「{target_name[:16]}」金额太小（仅约 ¥{target_mv:,.0f}），如果有空可顺手并入同类主仓，减少花哨代码。"
            )

    # 2. 增量资金单向打卡（只买不卖，优雅拉平；若处于左侧防飞刀拦截则提醒蓄水等待，绝不自相矛盾）
    if verdict:
        priority_cls = verdict.get("priority_target")
        priority_dev = verdict.get("priority_deviation", 0)
        if priority_cls and priority_dev < 0:
            dev_pct_str = f"{priority_dev * 100:+.1f}%"
            short_c = _short_name(priority_cls)
            priority_sig = next(
                (s for s in (verdict.get("signals") or []) if s.get("asset_class") == priority_cls),
                None,
            )
            is_left_blocked = bool(
                priority_sig
                and (
                    "趋势左侧" in str(priority_sig.get("timing") or "")
                    or "左侧下跌" in str(priority_sig.get("override") or "")
                    or (
                        priority_sig.get("raw_signal") in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY")
                        and priority_sig.get("signal") == "HOLD_AND_WAIT"
                        and int(priority_sig.get("left_count") or 0) > 0
                    )
                )
            )
            if is_left_blocked:
                tips.append(
                    f"**零钱耐心蓄水**：当前最欠配的是「{short_c}」（偏离 {dev_pct_str}），但仍在左侧下跌通道中，闲钱先留在债基/货币里蓄水，等右侧企稳再动手。"
                )
            else:
                tips.append(
                    f"**零钱增量打卡**：当前最欠配的是「{short_c}」（偏离 {dev_pct_str}），如果手头刚好有闲钱想定投，顺手买 ¥100~200 即可自然拉平（以买代卖，绝不卖飞美股）。"
                )

    # 3. 纪律兜底备选
    if len(tips) < 2:
        tips.append(
            "**守住核心不追高**：把精力留在标普/纳指宽基和债基上，坚决不追半导体、MLCC 这类大起大落的单一概念，管住手就是最稳的复利。"
        )

    return tips[:2]


def build_execution_checklist(
    verdict: Optional[Dict[str, Any]] = None,
    portfolio: Optional[List[Dict[str, Any]]] = None,
    vix_val: Optional[Any] = None,
) -> str:
    """为 14:30 收盘前决断卡生成明确可执行的买/卖清单（买什么/买多少/怎么买 or 卖什么/卖多少/怎么卖）。"""
    signals = (verdict.get("signals") if verdict else []) or []
    if not signals:
        return ""

    vix = _extract_vix_val(vix_val)
    if vix is not None and vix >= 30.0:
        buy_pace = "当前 VIX≥30（**2.0x 极高赔率区**）→ 建议按平时定投额的 **2 倍力度**，或直接把各只目标 QDII **今日限购额度打满**"
    elif vix is not None and vix >= 20.0:
        buy_pace = f"当前 VIX={vix:.1f}（**1.5x 加码赔率区**）→ 建议按平时定投额的 **1.5 倍力度**分批补仓"
    else:
        buy_pace = "当前处于 **1.0x 常规赔率区** → 按平时标准定投额（如单笔 ¥100~¥200）稳步打卡即可"

    buy_blocks: List[str] = []
    sell_blocks: List[str] = []

    for s in signals:
        sig = s.get("signal", "")
        cls_name = s.get("asset_class", "")
        short_c = _short_name(cls_name)
        dev_pct = s.get("deviation_pct", "")
        positions = s.get("positions") or []
        if not positions and portfolio:
            positions = [
                p for p in portfolio
                if (p.get("asset_class") == cls_name or cls_name in str(p.get("asset_class", "")))
            ]

        if sig in ("TRIGGER_BUY", "TRIGGER_STRONG_BUY"):
            # 优先挑选长期底仓，其次普通持有，排除观察仓
            core_pos = [p for p in positions if "长期底仓" in (p.get("tags") or [])]
            normal_pos = [
                p for p in positions
                if "长期底仓" not in (p.get("tags") or []) and "观察仓" not in (p.get("tags") or [])
            ]
            chosen = (core_pos or normal_pos)[:3]
            if chosen:
                target_str = "、".join(
                    f"{p.get('name', '')[:20]}" + (f"(`{p.get('code')}`)" if p.get("code") else "")
                    for p in chosen
                )
            else:
                target_str = f"{short_c}核心宽基底仓（不买观察仓）"

            buy_blocks.append(
                f"📋 **买入执行清单（{short_c} · 偏离 {dev_pct}）**：\n"
                f"  · **买什么**：优先补长期底仓 👉 {target_str}\n"
                f"  · **买多少**：{buy_pace}\n"
                f"  · **怎么买**：15:00 前在支付宝申购；若单只 QDII 限购（如限 ¥10/¥100），分摊到同指数其他底仓即可"
            )

        elif sig == "TRIGGER_SELL":
            # 长期底仓只买不卖，仅挑非长底仓
            sellable = [p for p in positions if "长期底仓" not in (p.get("tags") or [])]
            if sellable:
                target_str = "、".join(
                    f"{p.get('name', '')[:20]}" + (f"(`{p.get('code')}`)" if p.get("code") else "")
                    for p in sellable[:3]
                )
                sell_blocks.append(
                    f"📋 **卖出/减仓清单（{short_c} · 超配 {dev_pct}）**：\n"
                    f"  · **卖什么**：非长底仓标的 👉 {target_str}（长期底仓严格执行“只买不卖”）\n"
                    f"  · **卖多少**：建议分批减仓 **1/3 ~ 1/2**，把大类超配比例拉回安全带\n"
                    f"  · **怎么卖**：15:00 前操作；先核对持有天数，**仅赎回持有 ≥ 7 天的份额**（避开 1.5% 惩罚费），同基金公司优先用「基金转换」省在途时间"
                )

    all_blocks = buy_blocks + sell_blocks
    return "\n\n".join(all_blocks)


def build_pyramid_action_card(
    slot: str,
    verdict: Optional[Dict[str, Any]] = None,
    portfolio: Optional[List[Dict[str, Any]]] = None,
    closing_signal: str = "",
    radar_has_reversal: bool = False,
    vix_val: Optional[Any] = None,
    compact: bool = True,
) -> str:
    """组装金字塔顶部动作卡（顶层 3 秒扫视 + 中层闲暇建议）。

    根据时段与信号强度自动适配：
    - 平淡日：展示 核心指令 + 一句话定心丸 + 行动警戒线 + 闲暇轻度建议；
    - 强信号日：展示 紧急动作提示 + 调仓指令，隐藏闲暇建议，促使用户聚焦主指令。
    """
    has_action = bool(closing_signal)
    if slot != "sat_morning" and verdict and verdict.get("overall_verdict") == "ACT":
        has_action = True

    # ── 1. 核心结论（大白话，绝不提'工作'）──
    if has_action:
        if closing_signal:
            verdict_line = f"🎯 **核心指令**：🟠 出现操作信号 👉 **{closing_signal}**（请看下方具体调仓指引）"
        else:
            verdict_line = "🎯 **核心指令**：🟠 大类偏离触线，建议关注再平衡（详见下方）"
    elif radar_has_reversal:
        verdict_line = "🎯 **核心指令**：🟡 雷达监测到底部企稳信号，供跟踪参考，无强制交易"
    else:
        if slot == "closing":
            verdict_line = "🎯 **核心指令**：🟢 维持观望 · 全天无需操作"
        elif slot == "morning":
            verdict_line = "🎯 **核心指令**：🟢 正常持有 · 组合处于安全配置带"
        elif slot == "evening":
            verdict_line = "🎯 **核心指令**：🟢 核心底仓卧倒 · 享受复利无需盯盘"
        elif slot == "sat_morning":
            verdict_line = "🎯 **核心指令**：🟢 周末休市 · 无需操作，享受周末"
        else:
            verdict_line = "🎯 **核心指令**：🟢 维持现状 · 各项指标处于安全舒适带"

    # ── 2. 一句话定心丸（AI 动态生成 + 本地确定性兜底）──
    reassurance = generate_ai_reassurance(
        verdict=verdict, portfolio=portfolio, vix_val=vix_val, has_action=has_action
    )

    # ── 3. 行动警戒线 ──
    thresholds = build_action_thresholds(verdict=verdict, portfolio=portfolio, vix_val=vix_val)
    thresholds_lines = "\n".join(f"  · {t}" for t in thresholds)
    threshold_block = f"📏 **行动警戒线**：\n{thresholds_lines}"

    # ── 4. 明确买卖执行清单（强信号日展示） vs 闲暇轻度建议（仅平淡日展示，早报精简跳过） ──
    exec_checklist = ""
    if has_action and slot == "closing":
        exec_checklist = build_execution_checklist(
            verdict=verdict, portfolio=portfolio, vix_val=vix_val
        )

    idle_block = ""
    if not has_action and not radar_has_reversal and not (compact and slot == "morning"):
        idle_tips = build_idle_optimization_tips(portfolio=portfolio, verdict=verdict)
        if idle_tips:
            tips_text = "\n".join(f"  {idx+1}. {t}" for idx, t in enumerate(idle_tips))
            idle_block = f"💡 **闲暇轻度建议**（若今日有空可打理，没空请直接忽略）：\n{tips_text}"

    card_parts = [
        verdict_line,
        reassurance,
    ]
    if exec_checklist:
        card_parts.append(exec_checklist)
    card_parts.append(threshold_block)
    if idle_block:
        card_parts.append(idle_block)

    return "\n\n".join(card_parts)
