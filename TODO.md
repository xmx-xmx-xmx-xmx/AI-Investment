# TODO —— 唯一待办真源

> **最后更新：2026-11-27**
> 历史（已完成明细 / 事故复盘 / 原始长文待办）→ `docs/archive/TODO_DONE_2026Q3.md`（编号 #xx 的来龙去脉去那里查）。
> 规则细则唯一来源：`docs/ACTION_RULES.md`；全模块深度审计报告：`docs/SYSTEM_AUDIT_20261005.md`。
> 本文件只放"现在状态 + 还没做的事"，**不再写实施流水账**；做完的条目直接删，需要留档的一两行摘要写进归档文件。
>
> **当前阶段**：#31 金字塔降噪、四时段作息分工（#N21）与 5 项实盘精准小补丁（#N22）已全部落地（758 用例全绿）→ **当前进入实盘观察期，后续择机推进 #29 持仓体检下沉**。
> **下一阶段节奏共识**：**#31 与 #N22 全部闭环 → 推进 #29 持仓体检下沉（29 只个基细分方向与逐只健康打标）**。

---

## 0. 状态快照（2026-11-27）

| 维度 | 值 |
|------|-----|
| 核心入口 | `python -m src.briefing <slot>`（6 时段）+ Render `bot_server.py` |
| 规模 | `src/` 39 模块（含 `briefing_modules` 12 子模块）；`briefing.py` 280 行门面；35 个测试文件（758 用例全绿） |
| 目标权重 | 固收45 / 美股30 / A股5 / 港股10 / 避险10（`src/constants.py` 唯一真源） |
| 分仓 | 长期底仓16 / 普通持有10 / 观察仓3（底仓表「标签」列） |
| 规则引擎 | 规则1 同主题业绩差（周六）· 2 同类分位（周六）· 3 回本提醒 · 5 单只保险丝+止盈 · 6 资讯×持仓映射 |
| 账本正确性 | L1 结算回执 + L2 结算前快照 + `failed` 状态 + 增量对账告警 + #30 决策日志 已落地；剩 L3 |
| CI | workflow_dispatch + 6 条 cron 兜底（判重）；job 超时 25 分钟 |
| 飞书表 | 6 张（底仓 / 交易流水 / 雷达观测 / 板块轮动配置 / 简报快照 / 决策日志），`TABLE_MAP` 见 `src/feishu_client.py` |

---

## 1. ✅ 最近事项（已全部了结）

| # | 事项 | 结果 |
|---|------|------|
| **N1** | 核实 10-03 周六复盘卡 | **确认未推**：09:00 bot dispatch 用的是修复前代码 → NameError 失败；09:10 的 cron 被 GitHub 延迟到 14:28 才跑，已滑出窗口 → `cron_guard` 判重跳过、**未补发**。硬证据 = 推送群「投资驾驶舱」10-03 全天 0 条消息。**用户决定不补推**，等下周正常排期 |
| **N2** | 各时段 builder 冒烟测试 | ✅ **已落地** `tests/test_builder_smoke.py`（14 例）：6 个 slot 逐个构建卡片 + 离线耗时上限（防漏打桩真打网络）。已用修复前版本对照验证 —— 精确复现 `NameError`、其余 slot 不受影响，证明确能拦住此类事故 |
| **N3** | `feishu_client.py` 不可达代码 | ✅ **已核查 = vulture 误报**：`while True`(147) + `for...else`(206) 控制流正确（成功路径 `break` 翻页 / 三次全失败才走 `else` 跳出），无可达性缺陷，不改代码 |
| **N4** | `.env` 未入库 | ✅ 已核查：未被 git跟踪，`git log --all -- .env` 无记录（历史从未提交） |
| **N5** | 周末 cron 兜底对齐与防双推 | ✅ **已闭环**：实测证实周六 09:00 与周日 19:00 飞书 Bot 均准时触发主链路（原"周末无 bot"假设作废）；将周末 cron 统一调整为 bot 后约 45 分钟（周六 09:45 `45 1 * * 6` / 周日 19:45 `45 11 * * 0`），彻底消除 cron 前置抖动抢跑双推风险 |
| **N6** | A股 2027+ 交易日历动态自愈机制 | ✅ **已落地** `src/holiday_gate.py`（增 3 例测试，全量 635 绿）：实现 exchange-calendars 越界时自动从新浪/akshare 接口（`tool_trade_date_hist_sina`）拉取最新交易日历 + 磁盘持久化（`data/cn_trading_days.json`），官方公布 2027 年后自动接入生效，彻底告别每年年底人工维护 |
| **N7** | 10-07 / 10-08 节假日及节后推送全量核验 | ✅ **已核查**：10-07 国庆休市自动静默 12:00/14:30 盘中卡，仅发早晚报；10-08 首个交易日 4 档卡片全量准时推送，左侧下跌拦截生效，夜盘流水结算入账通报正常 |
| **N8** | 根治 GitHub schedule 严重排队延迟导致的双推事故 | ✅ **已闭环**：排查实证 GitHub 免费 runner 排队延迟可达 4-5 小时，旧版单一 `SLOT_WINDOWS` 起点早于 Bot 触发时间，导致 09:15 早报 cron 延迟至 14:08 触发时错被认领为 closing 抢跑，15:15 收盘 cron 延迟至 20:45 触发时错被认领为 evening 抢跑。拆分 `DISPATCH_WINDOWS` 与紧凑 `FALLBACK_WINDOWS`，起点恒在 Bot 后约 15m 且超期弃跑，彻底杜绝跨界认领与提前双推。21 项测试全绿，全仓 636 绿 |
| **N9** | 忙人降噪补丁 + `compact`/`full` 双档开关（#31 先行落地版） | ✅ **已落地** `src/constants.py` + `src/notify.py` + `src/briefing.py` + `src/rules_engine.py` + `daily-run.yml`（新增 `tests/test_noise_reduction.py`，全仓 667 绿）：默认 `compact`（锁屏摘要标题 + 14:30 红绿灯表头 + 国内外要闻 3-4 条一句话合并 + 12:00 百字午休卡 + 规则 1 仅周六注入）；支持 `--full` / GitHub 变量 `BRIEFING_STYLE=full` / 手动触发下拉框随时切回完整版 |
| **N10** | WorkBuddy 8 个技能与 `MEMORY.md` 核心规则仓库化（#44） | ✅ **已落地** `.agents/skills/`（8 个标准 `SKILL.md` 技能包 + 诊断脚本与参考文档，完成脱敏与最新基线同步）+ `docs/PROJECT_MEMORY.md`（刷新权重、双窗口防双推、2027+ 日历自愈、双档简报等最新工程红线）+ `CLAUDE.md` §4 索引，彻底消除 `.workbuddy/` gitignore 带来的跨环境知识断代风险 |
| **N11** | 结算双写防漏记防御与 C 级瑕疵清理（#45 & C 级瑕疵） | ✅ **已闭环**：`src/pending_resolver.py` 逆转写入顺序（底仓表优先写入，确认无误再置交易流水表为 `completed`；底仓写失败则保留流水 `pending`，防止静默漏记并允许下轮幂等重算）；引入 3 次指数退避重试；修复 `confirm_nav` 与 `_apply_long_bottom_override` 的 `deviation_pct` 参数语义 |
| **N12** | 行情数据层网络韧性强化（#13 tenacity 重试） | ✅ **已落地** `src/market_data.py`（新增 `tests/test_market_data.py` 重试测试，全仓 670 绿）：对关键行情抓取函数（ETF、美股指数、美债、VIX、恒指/A指/港股、汇率等）统一注入轻量重试（`stop_after_attempt(2)` + 指数退避，测试环境 `wait_none` 即时完成），有效平抑外网瞬时抖动 |
| **N13** | 早间提早至 07:30 与冬令时 22:00 宽窗口适配 | ✅ **已落地** `src/cron_guard.py` + `daily-run.yml` + `tests/test_cron_guard.py`（全仓 672 绿）：早报触发窗口更新为 07:00~09:30（Bot 07:30，兜底 cron 08:15）；夜报触发窗口宽容更新为 20:30~23:00（同时原生包容夏令时 21:00 与冬令时 22:00，兜底 cron 设在 22:45），杜绝因作息微调发生时段误认抢跑 |
| **N14** | 冷却期小额打卡与 QDII 限额自动豁免落地 | ✅ **已落地** `src/strategy.py` + `tests/test_strategy.py`（增 4 例，全仓 680 绿）：单笔小额定投打卡（<=100元）及 QDII 限额申购（<=200元）自动豁免 3 天冷却，支持每日打卡抢限额；单笔较大买入仍受冷却保护防止冲动追涨；清理陈旧文案 |
| **N15** | `briefing.py` 拆包重构（#15 工程基石） | ✅ **已落地** `src/briefing_modules/`（10 个子模块：headers / receipt / news / market_blocks / sector_blocks / valuation / signals / snapshots / narrator / slots）+ 257 行门面 `src/briefing.py`（100% 向后兼容 CLI、动态 monkeypatch 与旧导入）。静态名称扫描 `test_undefined_names.py`（29/29 绿）、冒烟测试 `test_builder_smoke.py`（20/20 绿）、全仓 680 用例全绿 |
| **N16** | 决策日志表全自动落盘（#30）与美股行情日期守卫 | ✅ **已落地** 飞书新建「决策日志表」（`tblzyv0Y9NJxhYHS`）+ `src/briefing_modules/decision_log.py` + `src/feishu_client.py`：推送后自动静默追加决策结论、建议动作、触发规则、总市值（全组合资金盘子）与偏离度（耗时+0.2s零Token）；`src/market_data.py` 新增 fast_info 守卫与日期穿透标定，彻底解决隔夜日 K 线未入库导致将前天大跌误报为昨天收盘的问题。新增 `tests/test_decision_log.py`，全仓 29 测试文件、686 用例全绿 |
| **N17** | 补齐 4 大核心基础模块测试（#16） | ✅ **已落地** 新增 4 个专属测试文件：`tests/test_advisor.py` (9例) + `tests/test_price_updater.py` (6例) + `tests/test_feishu_client.py` (14例) + `tests/test_earnings_calendar.py` (6例)，共新增 35 项测试；全面覆盖估值偏离度/多币种折算、行情智能路由/容灾缓存、飞书网络指数退避重试/分页聚合、美股财报日程/历史盈余超预期对比。全仓 33 测试文件、721 用例全绿 |
| **N18** | "不动日"金字塔重构与闲暇建议落地（#31） | ✅ **已落地** `src/briefing_modules/pyramid.py` + `slots.py` + `tests/test_pyramid.py`（新增 9 例测试，全仓 34 测试文件、730 用例全绿）：实现金字塔三层架构，顶层 3 秒直达（红绿灯核心指令 + 数据驱动定心丸 + 行动警戒线距离量化）；中层平淡日闲暇轻度优化建议（观察仓瘦身转换、欠配大类单向增量打卡以买代卖、规避单一行业追高），强信号日自动抑制；底层平淡日紧凑折叠。 |
| **N19** | 多源大模型降级路由、DeepSeek 双层思考模式与进程级熔断 | ✅ **已落地** `src/llm.py` + `pyramid.py` + `narrator.py` + `news.py` + `slots.py` + `global_news.py` + `radar.py` + `daily-run.yml` + `tests/test_llm_fallback.py` + `tests/test_pyramid.py`（741 用例全绿）：精简移除 Google Gemini，建立 DeepSeek 官方 API（Tier 1，默认 `deepseek-flash`）→ SiliconFlow（Tier 2，基底兜底，默认 `deepseek-ai/DeepSeek-V3.2`）稳定双梯队；实现 DeepSeek 双层思考参数分流（展示/轻量层显式 `thinking.type=disabled` 杜绝 100% token 被思考耗尽导致正文为空，简报分析层 `thinking.type=enabled, reasoning_effort=low` 兼顾深度推演）；注入 401/402/403 鉴权余额进程级熔断防重试；真实记录生效模型标识；修复周末休市调仓幻觉与 VIX 纯数字正则解析。 |
| **N20** | 底仓单次加载缓存、飞书 HTTP 5xx 重试与空仓熔断守卫 | ✅ **已落地** `src/advisor.py` + `src/feishu_client.py` + `src/price_updater.py` + `src/strategy.py` + `src/briefing_modules/slots.py` + `valuation.py` + `tests/test_advisor.py` + `tests/test_feishu_client.py` + `tests/test_strategy.py`（新增 4 项测试，全仓 35 文件、745 用例全绿）：根治 11-10 14:30 飞书写后读抖动导致卡片上下数据分裂事故；引入进程内底仓缓存（`_PORTFOLIO_CACHE`，TTL 180s）与时段单次读取透传，单次运行飞书全量读请求从 7+ 次直降至 1 次；`price_updater` 批量写回后自动清缓存；`feishu_client` 补齐 HTTP 5xx/429 指数退避重试与 token 实例级复用；`judge_from_feishu` 新增空仓安全熔断（`degraded=True`），严禁把网络超时算出 ¥0.01 与 -45% 虚假调仓信号。 |
| **N21** | 四时段作息定制分工、午间 AI 脱水资讯、14:30 买卖执行清单与抄底进度条 | ✅ **已落地** `src/briefing_modules/valuation.py` + `slots.py` + `headers.py` + `news.py` + `pyramid.py` + `decision_log.py` + `src/strategy.py` + `src/pending_resolver.py`（新增 7 项测试，全仓 35 文件、752 用例全绿）：① 周六早报补齐周五实际盈亏与总市值（修复周六决策日志总市值为 0），周一早报隐藏三天前的上周五盈亏；② 飞书真表归并 OCR 错字 `019172 (QDID)` 5.96 份至 `019173 (QDII)`（245.56 份）并对齐流水链，`_normalize_name` 新增 `QDID->QDII` 纠错；③ 消除左侧拦截日下方机械复读 `【增量资金优先方向】` 的上下打架，改为 `【增量资金候补方向】` 并修复决策日志误判；④ 行动警戒线注入客观下跌通道计数（如 `11/11 只仍在 5 日下跌通道`）与 VIX 赔率刻度（`1.5x / 2.0x`）；⑤ 按真实作息重构四时段（07:30 隔夜轻快报、12:00 AI「事件→影响」脱水资讯、14:30 无操作极简/有操作展开「买什么·买多少·怎么买 / 卖什么·卖多少·怎么卖」清单、22:00 每日唯一完整复盘）。 |
| **N22** | 实盘 5 项精准小补丁（美股单边休市复盘、14:30 VIX/橙灯去噪、UTC 时区与短债死区） | ✅ **已落地** `src/briefing_modules/slots.py` + `valuation.py` + `headers.py` + `pyramid.py` + `decision_log.py` + `src/holiday_gate.py` + `src/news_fetcher.py` + `src/price_updater.py`（新增 6 项测试，全仓 35 文件、758 用例全绿）：① 感恩节等美股单边休市 22:00 不再 `SKIP`，切「晚间复盘」推国内确认盈亏并给美股指数穿透加 `if us_open_fn()` 防重复算账；春节/国庆国内休市明确标「假期指数估算」且绝不写库污染净值；② 14:30 补传 VIX 根治恐慌日误报平稳；③ 外部雷达 `🔵 底部反转` 不再把 14:30 误染橙灯；④ 过滤早报“每日要闻速递”目录水贴 + 左侧拦截时闲暇建议改为“零钱耐心蓄水”；⑤ `holiday_gate.py` 与 `decision_log.py` 全量改用北京时间 `_today_cn()/tz_cn`，`detect_fund_trend` 增 `-0.3%` 死区防短债微跌误标左侧下跌。 |

---

## 2. 🔭 观察期（被动看推送，不改代码）

- 周六首个「📡 同类对比」卡 → 决定是否给**短债豁免**（若证实误导）。⚠️ 10-03 未推（见第 1 节 N1），首次真跑顺延到 **10-10**
- cron 兜底是否安静（有无重复推送 / 凌晨误告警）
- 忙人降噪补丁实测体感：锁屏标题信息量是否够用、核心要闻 3-4 条一句话是否漏关键大事、14:30 红绿灯是否准确
- E+F（变化感知 + 叙事化）在真实推送中的表现：无变化日"维持不动"是否合理、有变化日是否真讲了"变了什么"
- 战略：**再平衡闭环首跑**（规则2 点名 → 用户卖出 → 首次验证 `_apply_sell` 份额正确扣除，该路径从未真机跑过）；动态纪律等 #30 攒 3 个月数据，年底评估

---

## 3. 📋 待办池

### P0 —— 临近安全红线与知识持久化

> ✅ **当前 P0 已全部清零**（E1 2027+ 日历自愈 N6、E2 周末 cron 对齐与防双推 N5/N8、E5 技能与记忆仓库化 N10 均已闭环）。

### P1 —— 核心重构与决策提升（当前推进：#29 持仓体检下沉）

| # | 待办 | 工时 | 要点 |
|---|------|------|------|
| **29** | **持仓体检（下沉到 29 只个基，业务核心）** | 1-2 天 | 告别宏观 5 大类泛泛而谈；对持仓逐只打标（健康/观察/换仓/止盈）；**[借鉴开源项目 FriesTrader，详见 §6]** 引入 **Signal Gate 门控**（未异动记 `no_signal` 跳过网络搜索，仅异常时定向靶向搜索归因，省配额防超时）+ **Fixed-Rubric 固定标尺评级**（防大模型评级漂移） |
| **38-L3** | 快捷指令扫失败短信 → 自动标记 `failed` + 回滚 | 半天 | 抓"结算了实际失败的单"（9/24 类），reconcile 抓不到这类 |
| **4** | 平淡日折叠（剩 VIX/市场/新闻/财报/雷达/国际 6 块） | 2-3 天 | 板块轮动/宏观/LLM 卫生/要闻去重已做；优先级排在 #29–#31 之后 |
| **5** | 参考卡：今日值得多看一眼 | 1-2 天 | 释放 `judge()` 已有硬信号，零新数据源，措辞止于"参考" |
| **8** | VIX 动态赔率（定投金额随恐慌指数变） | 1-2 天 | `strategy.py` 接 `fetch_vix()` |
| **9** | 技术面风控闸门（MA20 偏离>5% 否决买入 + ETF 溢价>2% 拦截） | 1-2 天 | 让参考卡讲"偏离/趋势/恐慌"三维 |
| **10** | YAML 配置化（constants/strategy/market_data 硬编码 → YAML） | 1-2 周 | 纯工程收益，降级；`config_loader` 已于 10-01 删除，需按需重建 |

### P2 —— 本季度后 / 择机

| # | 待办 | 备注 |
|---|------|------|
| **39** | bot 对账指令 | 低优 |
| **11** | 机器人命令（`@机器人 雷达/早报/收盘`、`买入 [名称] [金额]`） | 3-5 天；前置：机器人需回群 + 事件订阅 `im.message.receive_v1`，见归档 |
| **12** | 基本面估值（PE/PB/ROE/股息率） | `legacy_gems` 已于 10-01 删除，需从 git 历史找回或重写 |
| **14** | 宏观敏感度改 YAML | 随 #10 |
| **17** | prompt 微调（max_tokens/temperature A/B） | 等观察期有结论 |
| **18** | 飞书仪表盘（饼图/市值趋势） | 锦上添花 |
| **24** | 快捷指令 OCR 换模型（只改 `Qwen_Core` 动作[2] 的 model；不能用推理型） | 步骤见 `docs/MANUAL_OPS.md` #24 |
| **25** | Render 面板 Start Command 钉死 `uvicorn bot_server:app --host 0.0.0.0 --port $PORT` | 用户操作，见 `docs/MANUAL_OPS.md` #25 |
| **S2** | 每季度跑一次 vulture 死代码扫描 | 命令见审计报告 |
| 低优挂起 | 费率按需取数 · 限购状态自动刷新 · 86 行老流水回填（维持不回填） | 等 #29 换仓分析真需要时再说 |

### P3 —— 远期

| # | 待办 | 前置 |
|---|------|------|
| **19** | 策略回测 | 简报快照攒 3-6 个月 |
| **20** | 飞书高级卡片 | 等 #4 定简报形态 |
| **21** | 模拟盘（`ENV=paper`） | — |
| **22** | 雷达深度分析 / 行业研报 | — |
| **23** | Scriptable iOS 桌面小组件 | — |

---

## 4. 🗑️ 已废弃 / 不再做

| 项 | 原因 |
|----|------|
| 手动同步 TARGET_WEIGHTS 到宪法 | 已改为从 `constants.TARGET_WEIGHTS` 动态拼 |
| 三层 LLM 降级链 | 已改两层，代金券只覆盖两层 |
| 规则 4（固收超配提醒） | 用户否决"太吵"；固收超配由雷达超配闸门承担 |
| #35 网格通道 / #40 减仓通道 / #41 小米流水 | 已核实作废或闭环（见归档） |
| `auto_bill_parser` / `config_loader` / `investment_main.py` / `legacy_gems` | 10-01 审计清理已删，git 历史可恢复 |

---

## 5. 🏗️ 架构速查

- **行情** `market_data.py`（A/港/美股 ETF + 三大指数 + VIX + 美债 + 纳指期货 + 板块温差）
- **策略** `strategy.py`（仓位健康 / 长底仓锁定 / 防飞刀 / 冷却期）
- **简报** `briefing.py`（272 行门面，底层拆分为 `briefing_modules/` 11 个子模块：headers / receipt / news / market_blocks / sector_blocks / valuation / signals / snapshots / narrator / slots / decision_log）
- **规则** `rules_engine.py`（1/3/5）· `peer_rank.py`（2）· `news_mapper.py`（6）
- **账本** `pending_resolver.py` + `reconcile.py`
- **雷达** `radar.py`（超配闸门）
- **飞书** `feishu_client.py`（`get_feishu_client_or_none()` 本地隔离）
- **LLM** `llm.py` + `prompt_templates.py`

### 常用命令

```bash
python -m src.briefing morning|midday|closing|evening|sat_morning|sun_evening [--compact|--full]
python -m src.price_updater --dry-run
python -m src.pending_resolver --dry-run
python -m src.radar --dry-run
.venv/bin/python -m pytest tests/ -q

# 推送（国内网络需走 Clash 7890）
git -c http.proxy=http://127.0.0.1:7890 -c https.proxy=http://127.0.0.1:7890 push origin main
```

---

## 6. 📚 外部开源与架构参考（备选借鉴）

### [FriesTrader](https://github.com/YizhiSong/FriesTrader) (YizhiSong/FriesTrader)
> 💡 **引入说明（2026-11-13）**：经小红书分享检索发现该开源美股交易 Agent 项目，评估后将其优秀架构设计（如确定性安全隔离、定量门控、客观标尺）登记在此，作为后续 #29 持仓体检下沉与 #5 参考卡的工程设计参考。

- **定位**：基于 Robinhood Agentic Trading MCP 的全自动 AI 交易代理，由硬编码规则（`risk_rules.json`）约束仓位上限与标的白名单，利用 Claude 定时无头运行。
- **与本项目共鸣点**：
  - **确定性代码管死安全**：AI 大模型绝对无法绕过风控规则，只负责逻辑推演与归因解释；
  - **全链路结构化审计**：决策过程追加记录（类似本项目的飞书决策日志表）；
  - **低成本调度**：依赖定时触发与批处理，不维持高成本常驻守护进程。
- **对本项目的可借鉴机制（待 #29 / #5 选型）**：
  1. **Signal Gate（定量信号门控）**：先由 Python 脚本计算涨跌幅/偏离度/分位阈值，未触发阈值的标的直接标记 `no_signal` 跳过网络搜索与大模型分析，把 Tavily 搜索和 LLM 算力压在少数真正异常的个基上（大幅防超时与省 Token）；
  2. **Fixed-Rubric（固定标尺评级）**：Prompt 强约束大模型必须按照严格量化映射表输出标签与理由，杜绝提示词漂移导致同一标的评级忽高忽低；
  3. **Phase A / Phase B 两段式提案复核**：周末/收盘生成待办提案（如观察仓清理候补、止盈线触碰），下个交易日 14:30 自动带入最新价格复核，形成跨时段决策闭环。
- **明确不采用项**：
  - 全自动实盘下单（场外基金有 QDII 限额、转换费率阶梯与扣款确认延迟，保留“系统算好精准建议 + 用户手动打卡”最稳妥）；
  - 200 日均线一刀切禁买（与核心大类资产逆向再平衡逻辑冲突）。

