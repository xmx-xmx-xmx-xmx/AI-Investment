# -*- coding: utf-8 -*-
"""节假日前置熔断测试（2026-09-23，TODO #28）。

覆盖三件事：

1. **三市场日历判断** —— A股(XSHG) / 港股(XHKG) / 美股(XNYS)。
   港股是 2026-09-23 审计时才补上的（此前完全没有，见 TODO §1.12）。

2. **日期越界兜底** —— exchange-calendars 的 XSHG 节假日**只记录到 2026 年底**，
   2027-01-01 起 `is_session()` 会抛 `DateOutOfBounds`。本模块必须**降级而不是抛异常**：
   `pending_resolver` 是流水线第一步且每次运行都调用它，一抛就整条失败。

3. **`holiday_notice()` 展示口径** —— 只有**部分市场**休市才提示；
   周末/长假全部休市是常态，不该在卡片上提醒。

⚠️ 所有断言都用**显式日期**，绝不依赖"今天"，否则会变成时间炸弹。
⚠️ 日期值取自 exchange_calendars 实测，不是猜的。
"""

from __future__ import annotations

import logging
from datetime import date

import pytest

from src import holiday_gate as hg


@pytest.fixture(autouse=True)
def _clean_calendar_cache():
    """每个用例前后清空日历与降级状态，避免缓存/告警去重互相污染。"""
    hg._reset_calendar_cache()
    yield
    hg._reset_calendar_cache()


# ═══════════════════════════════════════════════════════════════
# 1. 三市场日历判断（真实日期）
# ═══════════════════════════════════════════════════════════════

class TestMarketOpen:
    def test_mid_autumn_cn_closed_hk_us_open(self):
        """2026-09-25 周五 · 中秋节：只有 A 股休市。"""
        d = date(2026, 9, 25)
        assert hg.is_cn_market_open(d) is False
        assert hg.is_hk_market_open(d) is True
        assert hg.is_us_market_open(d) is True

    def test_christmas_hk_us_closed_cn_open(self):
        """2026-12-25 周五 · 圣诞：港股 + 美股休市，A 股反而开市。"""
        d = date(2026, 12, 25)
        assert hg.is_cn_market_open(d) is True
        assert hg.is_hk_market_open(d) is False
        assert hg.is_us_market_open(d) is False

    def test_hk_only_holiday(self):
        """2026-10-19 周一：港股休市但 A 股开市。

        这正是"港股没接日历"会误导人的场景 —— midday/closing 被 CN 门控放行，
        港股块却拿着上一交易日的数据。见 TODO §1.12 缺口 ①。
        """
        d = date(2026, 10, 19)
        assert hg.is_cn_market_open(d) is True
        assert hg.is_hk_market_open(d) is False
        assert hg.is_us_market_open(d) is True

    def test_normal_trading_day_nothing_closed(self):
        assert hg.closed_markets(date(2026, 9, 24)) == []

    def test_weekend_all_closed(self):
        assert hg.closed_markets(date(2026, 9, 26)) == ["A股", "港股", "美股"]

    def test_generic_market_argument_matches_wrappers(self):
        d = date(2026, 9, 25)
        assert hg.is_market_open("cn", d) == hg.is_cn_market_open(d)
        assert hg.is_market_open("hk", d) == hg.is_hk_market_open(d)
        assert hg.is_market_open("us", d) == hg.is_us_market_open(d)


# ═══════════════════════════════════════════════════════════════
# 2. 下一交易日
# ═══════════════════════════════════════════════════════════════

class TestNextTradingDay:
    def test_trading_day_returns_itself(self):
        """d 本身是交易日 → 返回 d（含 d 语义，pending_resolver 依赖这点）。"""
        assert hg.next_cn_trading_day(date(2026, 9, 24)) == date(2026, 9, 24)

    def test_mid_autumn_skips_weekend(self):
        """中秋周五 → 顺延到周一。"""
        assert hg.next_cn_trading_day(date(2026, 9, 25)) == date(2026, 9, 28)

    def test_national_day_seven_day_gap(self):
        """国庆长假：10/1 → 10/8（连休 7 天，验证 30 天扫描窗口足够）。"""
        assert hg.next_cn_trading_day(date(2026, 10, 1)) == date(2026, 10, 8)

    def test_weekend_only_gap(self):
        assert hg.next_cn_trading_day(date(2026, 9, 19)) == date(2026, 9, 21)


# ═══════════════════════════════════════════════════════════════
# 3. 越界兜底（XSHG 只记录到 2026 年底）
# ═══════════════════════════════════════════════════════════════

class TestOutOfBoundsFallback:
    def test_boundary_day_still_uses_calendar(self):
        """2026-12-31 仍在日历范围内 → 必须走日历，不能降级。"""
        assert hg.is_cn_market_open(date(2026, 12, 31)) is True

    def test_does_not_raise_after_calendar_bound(self):
        """2027 年起不得抛 DateOutOfBounds。"""
        for d in (date(2027, 1, 1), date(2027, 1, 6), date(2027, 3, 1)):
            assert isinstance(hg.is_cn_market_open(d), bool)

    def test_falls_back_to_weekday_after_bound(self):
        assert hg.is_cn_market_open(date(2027, 1, 6)) is True   # 周三
        assert hg.is_cn_market_open(date(2027, 1, 9)) is False  # 周六

    def test_next_trading_day_after_bound(self):
        assert hg.next_cn_trading_day(date(2027, 1, 1)) == date(2027, 1, 4)  # 周五 → 周一
        assert hg.next_cn_trading_day(date(2027, 1, 6)) == date(2027, 1, 7)

    def test_warns_exactly_once_per_market(self, caplog):
        """越界告警必须去重 —— 每次运行都刷一遍会淹没真正的问题。"""
        with caplog.at_level(logging.WARNING):
            hg.is_cn_market_open(date(2027, 1, 6))
            hg.is_cn_market_open(date(2027, 3, 1))
            hg.next_cn_trading_day(date(2027, 5, 5))
        warns = [r for r in caplog.records if "越界" in r.getMessage()]
        assert len(warns) == 1

    def test_hk_and_us_calendars_still_in_range(self):
        """对比：XHKG / XNYS 记录到 2027-09，2027 年初**不该**降级。"""
        assert hg.is_hk_market_open(date(2027, 1, 6)) is True
        assert hg.is_us_market_open(date(2027, 1, 6)) is True


# ═══════════════════════════════════════════════════════════════
# 4. 日历整体不可用时的降级
# ═══════════════════════════════════════════════════════════════

class TestCalendarUnavailableFallback:
    def test_get_calendar_failure_degrades_to_weekday(self, monkeypatch):
        import exchange_calendars as ec

        def boom(*_a, **_k):
            raise RuntimeError("simulated: no calendar data")

        monkeypatch.setattr(ec, "get_calendar", boom)
        hg._reset_calendar_cache()

        # 节假日识别不出（中秋周五被当普通工作日）—— 这是降级的代价
        assert hg.is_cn_market_open(date(2026, 9, 25)) is True
        assert hg.is_hk_market_open(date(2026, 9, 25)) is True
        # 但周末仍能识别
        assert hg.is_cn_market_open(date(2026, 9, 26)) is False

    def test_next_trading_day_degrades_to_weekday(self, monkeypatch):
        import exchange_calendars as ec

        def boom(*_a, **_k):
            raise RuntimeError("simulated: no calendar data")

        monkeypatch.setattr(ec, "get_calendar", boom)
        hg._reset_calendar_cache()
        # 降级的代价：只认周末，认不出节假日 → 中秋（周五）被当普通交易日返回自身
        assert hg.next_cn_trading_day(date(2026, 9, 25)) == date(2026, 9, 25)
        # 但周末仍会被跳过
        assert hg.next_cn_trading_day(date(2026, 9, 26)) == date(2026, 9, 28)


# ═══════════════════════════════════════════════════════════════
# 5. holiday_notice() 展示口径
# ═══════════════════════════════════════════════════════════════

class TestHolidayNotice:
    def test_partial_closure_cn_only(self):
        assert hg.holiday_notice(date(2026, 9, 25)) == \
            "**🏖️ 今日休市**：A股（港股、美股 正常交易）"

    def test_partial_closure_hk_and_us(self):
        assert hg.holiday_notice(date(2026, 12, 25)) == \
            "**🏖️ 今日休市**：港股、美股（A股 正常交易）"

    def test_all_open_returns_empty(self):
        assert hg.holiday_notice(date(2026, 9, 24)) == ""

    def test_all_closed_returns_empty(self):
        """全部休市（周末/长假）是常态，不该在卡片上提醒。"""
        assert hg.holiday_notice(date(2026, 9, 26)) == ""


# ═══════════════════════════════════════════════════════════════
# 6. 接入行为（briefing 层）
# ═══════════════════════════════════════════════════════════════

@pytest.fixture
def _no_network(monkeypatch):
    """切断 briefing 里的外部抓取，并保护被就地 pop 的代理环境变量。"""
    import os

    import src.net_guard as ng

    proxy_keys = ("http_proxy", "https_proxy", "HTTP_PROXY",
                  "HTTPS_PROXY", "all_proxy", "ALL_PROXY")
    saved = {k: os.environ.get(k) for k in proxy_keys}

    def boom(*_a, **_k):
        raise RuntimeError("no network in test")

    monkeypatch.setattr(ng, "import_ak", boom)
    monkeypatch.setattr(ng, "import_yf", boom)
    yield
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


class TestBriefingWiring:
    def test_asia_pacific_hk_closed_shows_notice_not_stale_prices(
        self, monkeypatch, _no_network
    ):
        """港股休市 → 亚太块显式标注休市，不再引用上一交易日的恒生数据。"""
        from src import briefing

        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: False)
        out = briefing._build_asia_pacific_market()

        assert "港股" in out
        assert "今日休市" in out
        assert "恒生指数:" not in out          # 不得出现陈旧数字行

    def test_asia_pacific_hk_open_keeps_price_section(self, monkeypatch, _no_network):
        """港股开市 → 正常走抓取分支（拿不到数据时也不该误报"休市"）。"""
        from src import briefing

        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: True)
        out = briefing._build_asia_pacific_market()
        assert "今日休市" not in out

    def test_global_snapshot_marks_stale_hk(self, monkeypatch, _no_network):
        """全球市场块：港股休市时恒生行要带「（上一交易日）」标注，开市时不能带。"""
        import pandas as pd

        import src.net_guard as ng
        from src import briefing

        class _FakeAk:
            def stock_hk_index_spot_sina(self):
                return pd.DataFrame([
                    {"名称": "恒生指数", "最新价": 26000.0, "涨跌幅": 1.23},
                    {"名称": "恒生科技", "最新价": 5800.0, "涨跌幅": -0.45},
                ])

        monkeypatch.setattr(ng, "import_ak", lambda *a, **k: _FakeAk())
        monkeypatch.setattr(briefing.market_data, "fetch_us_index", lambda *a, **k: None)
        monkeypatch.setattr(briefing.market_data, "fetch_us_etf", lambda *a, **k: None)

        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: False)
        closed_out = briefing._build_global_market_snapshot()
        assert "恒生指数" in closed_out
        assert closed_out.count("（上一交易日）") == 2  # 恒生指数 + 恒生科技

        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: True)
        open_out = briefing._build_global_market_snapshot()
        assert "恒生指数" in open_out
        assert "（上一交易日）" not in open_out


# ═══════════════════════════════════════════════════════════════
# 7. 死代码不得复活（TODO #28 的回归锁）
# ═══════════════════════════════════════════════════════════════

class TestDeadCodeRemoved:
    def test_briefing_dead_code_gone(self):
        from src import briefing

        assert not hasattr(briefing, "_should_skip")
        assert not hasattr(briefing, "_US_GATED")

    def test_holiday_gate_dead_code_gone(self):
        assert not hasattr(hg, "market_status")
        assert not hasattr(hg, "next_us_trading_day")
        assert not hasattr(hg, "tz_cn")


# ═══════════════════════════════════════════════════════════════
# 8. 动态 A 股交易日历自愈机制（2027+ 跨年接管测试）
# ═══════════════════════════════════════════════════════════════

class TestDynamicCnTradingCalendar:
    def test_dynamic_calendar_takes_over_when_year_available(self, monkeypatch):
        """当动态接口提供 2027 交易日时，精准识别元旦休市与首个开市日。"""
        fake_2027_sessions = {
            date(2027, 1, 4),  # 周一开市
            date(2027, 1, 5),  # 周二开市
        }
        monkeypatch.setattr(hg, "_get_cn_dynamic_sessions", lambda: fake_2027_sessions)

        # 2027-01-01 周五虽然是工作日，但不在交易日表中（元旦放假）→ 必须判定为 False（休市）
        assert hg.is_cn_market_open(date(2027, 1, 1)) is False
        # 2027-01-04 周一在交易日表中 → True（开市）
        assert hg.is_cn_market_open(date(2027, 1, 4)) is True
        # 2027-01-01 之后的下一个交易日精准定位到 01-04
        assert hg.next_cn_trading_day(date(2027, 1, 1)) == date(2027, 1, 4)

    def test_disk_cache_load_and_save(self, tmp_path, monkeypatch):
        """测试磁盘缓存写入与读取流程。"""
        cache_file = tmp_path / "test_cn_calendar.json"
        monkeypatch.setattr(hg, "_CN_CALENDAR_CACHE_PATH", cache_file)

        test_dates = {date(2027, 1, 4), date(2027, 1, 5)}
        hg._save_cn_cached_sessions(test_dates)
        assert cache_file.exists()

        loaded = hg._load_cn_cached_sessions()
        assert loaded == test_dates

    def test_dynamic_sync_graceful_fail_on_network_error(self, monkeypatch):
        """网络异常或接口挂死时 fail-silent，平滑降级为工作日判断。"""
        from src import net_guard as ng

        class _BrokenAk:
            def tool_trade_date_hist_sina(self):
                raise RuntimeError("connection timed out")

        monkeypatch.setattr(ng, "import_ak", lambda: _BrokenAk())
        # 不抛异常，周三降级为 True
        assert hg.is_cn_market_open(date(2027, 1, 6)) is True


# ═══════════════════════════════════════════════════════════════
# 9. 美股单边休市（如感恩节）与国内单边休市（如春节/国庆）晚间复盘逻辑
# ═══════════════════════════════════════════════════════════════

class TestEveningAndValuationHolidayHandling:
    def test_evening_runs_on_us_only_holiday_thanksgiving(self, monkeypatch):
        """美股单边休市（A股/港股开市）→ 22:00 不再 SKIP，推「晚间复盘」且不抓美股期货。"""
        from src import briefing
        from src.briefing_modules import slots

        monkeypatch.setattr(briefing, "is_us_market_open", lambda *a, **k: False)
        monkeypatch.setattr(briefing, "is_cn_market_open", lambda *a, **k: True)
        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: True)
        monkeypatch.setattr(briefing, "holiday_notice", lambda *a, **k: "**🏖️ 今日休市**：美股（A股、港股 正常交易）")
        monkeypatch.setattr(briefing, "fetch_all_news", lambda **kw: [])
        monkeypatch.setattr(briefing, "load_portfolio", lambda: [])
        monkeypatch.setattr(briefing, "_filter_by_keywords", lambda a, p, top_n=8: [])
        monkeypatch.setattr(briefing, "_news_link_block", lambda a: "")
        monkeypatch.setattr(briefing, "_build_vix_block", lambda: "")
        monkeypatch.setattr(briefing, "_build_sector_parts", lambda **kw: ("", ""))
        monkeypatch.setattr(briefing, "_build_global_market_snapshot", lambda: "")
        monkeypatch.setattr(
            briefing,
            "_portfolio_value_summary",
            lambda label="auto", portfolio=None: "**💰 持仓速览**\n💵 今日盈亏（净值确认 · 美股休市）：🔻 ¥-120\n　总市值 ¥68,000",
        )
        monkeypatch.setattr(briefing, "_build_trade_summary", lambda: "")
        monkeypatch.setattr(briefing, "_save_snapshot", lambda *a, **k: None)
        monkeypatch.setattr(
            briefing,
            "_diff_against_last",
            lambda *a, **k: {"has_change": True, "is_first_run": True},
        )
        monkeypatch.setattr("src.strategy.judge_from_feishu", lambda *a, **k: {"overall_verdict": "HOLD", "signals": []})
        monkeypatch.setattr("src.radar.scan_radar", lambda **kw: {"signal_items": []})
        monkeypatch.setattr("src.global_news._build_global_news_brief", lambda: "")
        monkeypatch.setattr("src.global_news.build_global_news_for_ai", lambda: "")
        monkeypatch.setattr("src.earnings_calendar.fetch_weekly_earnings", lambda **kw: [])

        futures_called = {"flag": False}
        monkeypatch.setattr(
            briefing,
            "_build_us_futures_block",
            lambda: futures_called.update(flag=True) or "SHOULD_NOT_BE_CALLED",
        )
        captured_role = {}
        monkeypatch.setattr(
            briefing,
            "_ai_insight",
            lambda role, *a, **kw: captured_role.update(role=role) or "今日国内复盘正常。",
        )

        card = slots._build_evening()
        assert card != "SKIP"
        assert "晚间复盘" in card
        assert "美股今夜休市" in card
        assert "今日休市" in card
        assert futures_called["flag"] is False
        assert "不要虚构今晚美股开盘行情" in captured_role["role"]

        # 锁屏标题同步适配
        title, tpl = briefing._build_dynamic_header("evening", "🌆 夜盘前瞻", card)
        assert title == "🌆 晚间复盘｜今日确认 ¥-120｜美股休市"
        assert tpl == "indigo"

    def test_evening_skips_when_all_three_markets_closed(self, monkeypatch):
        """中美港三市全休（如工作日全球同休）→ 返回 SKIP。"""
        from src import briefing
        from src.briefing_modules import slots

        monkeypatch.setattr(briefing, "is_us_market_open", lambda *a, **k: False)
        monkeypatch.setattr(briefing, "is_cn_market_open", lambda *a, **k: False)
        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: False)

        assert slots._build_evening() == "SKIP"

    def test_valuation_skips_us_index_penetration_when_us_closed(self, monkeypatch):
        """美股休市但A股开市：美股QDII不拉前日美股指数重复算账，且盈亏标注（净值确认 · 美股休市）。"""
        from src import briefing
        from src.briefing_modules import valuation

        valuation._fund_estimate_cache.clear()
        monkeypatch.setattr(briefing, "is_cn_market_open", lambda *a, **k: True)
        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: True)
        monkeypatch.setattr(briefing, "is_us_market_open", lambda *a, **k: False)
        # 模拟国内短债已出今日净值(+0.02%)，美股QDII无今日净值
        monkeypatch.setattr(
            valuation,
            "_fetch_fund_nav_change",
            lambda code: {"pct": 0.02, "is_today": True} if code == "530028" else None,
        )
        us_fetch_called = {"flag": False}
        monkeypatch.setattr(
            briefing.market_data,
            "fetch_us_index",
            lambda ticker: us_fetch_called.update(flag=True) or {"change_pct": -3.5},
        )

        pf = [
            {
                "name": "建信短债债券C", "code": "530028", "asset_class": "固收资产",
                "investment_vehicle": "场外基金", "shares": 10000.0, "cost": 1.0,
                "latest_price": 1.0, "currency": "CNY", "tags": ["长期底仓"],
            },
            {
                "name": "南方纳斯达克100指数(QDII)C", "code": "016453", "asset_class": "美股资产",
                "investment_vehicle": "场外基金", "shares": 1000.0, "cost": 2.0,
                "latest_price": 2.0, "currency": "CNY", "tags": ["长期底仓"],
            },
        ]
        out = valuation._portfolio_value_summary(label="today", portfolio=pf)
        assert us_fetch_called["flag"] is False
        assert "💵 今日盈亏（净值确认 · 美股休市）：🔺 ¥+2" in out
        assert "⏳ 待更新：南方纳斯达克10" in out

    def test_valuation_labels_holiday_estimate_when_cn_closed_and_us_open(self, monkeypatch):
        """春节/国庆国内休市但美股开市：美股QDII穿透美股指数估算，并标注（假期指数估算）+ 节后重算提示。"""
        from src import briefing
        from src.briefing_modules import valuation

        valuation._fund_estimate_cache.clear()
        monkeypatch.setattr(briefing, "is_cn_market_open", lambda *a, **k: False)
        monkeypatch.setattr(briefing, "is_hk_market_open", lambda *a, **k: False)
        monkeypatch.setattr(briefing, "is_us_market_open", lambda *a, **k: True)
        monkeypatch.setattr(valuation, "_fetch_fund_nav_change", lambda code: None)
        monkeypatch.setattr(
            briefing.market_data,
            "fetch_us_index",
            lambda ticker: {"change_pct": 2.0},
        )

        pf = [
            {
                "name": "南方纳斯达克100指数(QDII)C", "code": "016453", "asset_class": "美股资产",
                "investment_vehicle": "场外基金", "shares": 5000.0, "cost": 2.0,
                "latest_price": 2.0, "currency": "CNY", "tags": ["长期底仓"],
            },
        ]
        out = valuation._portfolio_value_summary(label="today", portfolio=pf)
        # 10,000 * (2.0% * 0.95) = +190
        assert "💵 今日盈亏（假期指数估算）：🔺 ¥+190" in out
        assert "国内休市场外净值未更新，盈亏按美/港底层指数估算，总市值待节后重算" in out

