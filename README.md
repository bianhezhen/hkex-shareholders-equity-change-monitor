# HKEX Monitor — 港交所股权披露监控

自动抓取 **港交所权益披露（Disclosure of Interests, DI）** 页面数据的监控工具，支持：
- 按公司代码（`NSAllFormList`）批量拉取 `tickers.txt` 中配置的港股
- 按事件日期（`NSAllFormDateList`）拉取全市场（現有上市證券）

并生成样式化 HTML 报告，可选择通过 SMTP 推送到邮箱。

---

## 在线报告

[港股权益披露报告首页](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/) 提供全市场洞察、披露明细和两份 2026 年 4 月 11 日生成的历史报告。

- [股东权益变动洞察](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/insights.html)（举牌追踪、机会与风险清单）
- [今年以来明细](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/ytd.html) · [近期明细](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/latest.html)

- [年初至今权益披露](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/hkex_di_20260411.html)（914 家公司，9,956 份披露）
- [近 30 天权益披露](https://bianhezhen.github.io/hkex-shareholders-equity-change-monitor/hkex_latest_2026-03-12_to_2026-04-11.html)（479 家公司，3,092 份披露）

原始报告保存在 `docs/`，由 `build_site.py` 校验 SHA-256 后复制到新的 `site/` 目录。GitHub Pages 只部署这个目录。构建不依赖邮件配置、个人自选股或本地缓存。

### 使用 GitHub Actions 刷新和发布

在 [Publish HKEX DI Pages](https://github.com/bianhezhen/hkex-shareholders-equity-change-monitor/actions/workflows/pages.yml) 点击 **Run workflow**，选择 `main` 和以下一种模式。

| 模式 | 结果 |
|---|---|
| `refresh` | 拉取港交所公开数据，发布首页、`insights.html` 洞察、`ytd.html` 年内明细、`latest.html` 近期明细和两份历史报告 |
| `archives` | 只发布首页和两份历史报告。原有的动态报告会从站点移除 |
| `check` | 验证最近一周的真实数据和本地构建，不替换线上站点 |

**每天北京时间 07:00 计划刷新并发布**，对应 UTC 23:00（`0 23 * * *`），包含周末。实际发布时间取决于任务排队、抓取和部署耗时。仓库 **Settings → Secrets and variables → Actions → Variables** 中的 `ENABLE_DAILY_REFRESH=true` 启用定时刷新及相关构建文件推送后的刷新。设为 `false` 或不配置时，定时构建跳过，推送仅执行测试。邮件开关独立，Pages 无需任何个人 Secrets。

动态报告使用港交所按事件日期检索的全市场结果，保留有表格序号的披露，支持按公司名称、披露人或表格序号检索。滚动区间从香港当日往前推 30 天，包含首尾两日，与历史查询的日期口径一致。历史原件按公司排列，网址固定。

程序按月分页采集，逐页检查区间、记录总数和行数。最近 30 天覆盖的月份每次重抓，较早月份的公开数据最多复用 7 天。首次刷新需要加载完整区间。抓取不完整、校验失败或近期无数据时，工作流在部署前停止，保留上次发布的页面。

本地测试可使用以下命令。每次构建须指定新目录，以免混入以前的文件。

```bash
python3 -m pip install -r requirements.txt
python3 -B -m unittest discover -s tests -v
dest="site/run-$(date +%Y%m%d-%H%M%S)"
python3 -B build_site.py --refresh --dest "$dest"
# macOS 打开本次生成的洞察
open "$dest/insights.html"
```

### 股东权益变动洞察

完整刷新会一并生成 `insights.html`。在本地打开输出目录下的 `index.html`，点击「股东权益变动洞察」。如已有同次运行的 `ytd.html`、`latest.html` 和导航首页，可以离线重建洞察。将以下示例目录替换为实际输出目录。

```bash
python3 -B insights.py "$dest"
```

离线命令会检查查询日期及重叠记录，更新该目录的洞察页和首页入口，不刷新港交所数据。完整刷新会多取必要的跨年数据，供最近 31 个日历日、紧邻的前 31 日和前移 7 日的对照使用。离线快照若未覆盖完整前期，则前期留空。年内始于 1 月 1 日，最近事件可能有补报。

- **机会与风险清单**按证券分别列示增持、减持。同一证券可以同时入选。支持按董事及最高行政人员、机构样本、多日、大额、同向、分歧、单边和双向筛选。下方「逐项核查」保留未达清单门槛的买卖原表。
- **买卖范围**只取单项好仓代码 `1001(L)`、`1101(L)` 和 `1201(L)`。剔除撤回和被取替的原表，按序号去重。统计表格、涉及证券和不同事件日，不能由此还原市场净买卖。H 股权益比例按相应股类解释，详见[证监会说明](https://www.sfc.hk/en/faqs/Part-XV---Disclosure-of-interests/Disclosure-of-interests-in-PRC-issuers)。
- **筛选规则**只在两张清单中排除名称明示的 A 股、内资股和信托类证券。多日门槛为同一高管近期 3 天或年内 8 天，同一机构家族近期 2 天或年内 4 天。单表最高金额按好仓股数乘港元均价估算，高管至少 1,000 万港元、机构至少 1 亿港元。多人、多家机构、双方同向或相反、双向变动、机构 1001 买入或售后好仓低于 5% 也可触发。以上是研究筛选条件，不是监管阈值或投资建议。
- **举牌追踪**独立于机构名单。对表格 1 和 2 的单项 `1001(L)`、事后好仓至少 5% 的记录，按同一证券、股类和申报主体追踪，排除投行样本及与发行人同名的法团。后续不同日期的 `1101(L)` 高于举牌比例且未见中途出售，列为「举牌后加仓」。举牌或加仓达 7% 加标签供筛选。后续 `1201(L)` 列为「举牌后减持」，售后低于 5% 或出现 `1704(L)` 中断追踪。以本页所含年内和近期记录为限，较早的举牌只作近期加减持的背景。多名申报人整个期间的日期、代码、涉及股数、事后股数与比例一致时折叠展示，保留每份原表。不将数次申报买入股数当成全部持仓增量。
- **检索与复核**首页分别选取近期和年内的举牌后加仓实例，可点击查看完整轨迹。已核实的案例支持代码搜索及直达链接，例如 `insights.html#year-03636`。近期搜索无结果时也可查看年内匹配。股票代码及简称来自已核对的原表案例，未覆盖全市场。
- **身份核查**用表格 3A 识别董事及最高行政人员，用表格 2 全名匹配机构样本。投行样本不触发资管信号，同一机构家族合并观察。日期、股数、价格一致的申报提示重叠。核对配偶、信托、代客管理和受控法团身份后，再判断是否独立出资。附有解读的公开个案按原表序号匹配，任一引用失效或移出窗口后隐藏。
- **风险排查与跨线观察**参考[《如何在港股查公告》](https://www.xueqiu.com/9656826842/412158926)，按港交所[大股东](https://di.hkex.com.hk/di/NSStdCode.aspx?ft=CS&lang=ZH&hideBanner=1)和[董事](https://di.hkex.com.hk/di/NSStdCode.aspx?ft=DA&lang=ZH&hideBanner=1)代码表核对。单列同表借出加衍生工具淡仓、好仓股数相同而淡仓增加、后续归还或交付、先旧后新配售、股份担保和大股东门槛观察。保留股类与原表，不能仅凭相同主体认定为同一合约，也不推断已成交、锁价或清仓。未自动抓取每张原表的事前持仓、行情或 CCASS 数据。

## 功能概览

- 🔍 **批量抓取 HKEX DI 数据**：按 `tickers.txt` 中的代码逐一构造 `https://di.hkex.com.hk/di/NSAllFormList.aspx` 查询，使用线程池并发拉取
- 🌐 **全市场日期检索**：`generate_all_html_v1.py` 基于 `https://di.hkex.com.hk/di/NSAllFormDateList.aspx` 按“有關事件日期”抓取全市场披露
- 💾 **公司信息本地缓存**：`data/company_lookup.json` 缓存 stock_code → sid/cid/corpn 的映射，2000+ ticker 批量运行时避免重复查询 `NSSrchCorpList`
- 📊 **两类数据解析**：
  - **Main Table**：主要披露事项（披露人、原因、股数、均价、持股比例、事件日期等）
  - **Debenture Details**：若主表中 "Interests in Debentures" 为 Yes，则进入二级页面抓取债权明细
- 📝 **HTML 报告输出**：生成含摘要 digest + 原始表格的自包含 HTML 文件，写入 `output/` 或自定义目录
- 📧 **邮件推送**：通过 163（或 Gmail）SMTP 发送 HTML 报告
- 📅 **两种日期模式**：
  - **固定区间**：`generate_html.py` / `send_email.py` —— 用户指定起止日期，生成完整 "by company" 报告
  - **滚动窗口**：`generate_latest_html.py` / `send_latest_email.py` —— 自动取最近 N 天（默认 7 天），适合每日/每周增量
- ⏰ **定时测试**：可选的 GitHub Actions 邮件连通性测试，默认关闭

---

## 项目结构

```
hkex-shareholders-equity-change-monitor/
├── build_site.py              # 生成独立的 Pages 发布目录
├── market_reports.py          # 抓取最新数据并生成可搜索的报告
├── insights.py                # 全市场统计、报告生成与离线重建
├── capital_actions.py         # 高管及机构的机会和风险筛选
├── structural_risks.py        # 借股、衍生工具、配售、担保和跨线观察
├── disclosure_notes.py        # 逐份核对过的公开买卖案例
├── docs/                      # 首页和两份固定历史报告
├── templates/market.html.in   # 动态报告模板
├── generate_html.py           # 核心：抓取 + 解析 + 渲染 HTML（含线程池、lookup cache）
├── generate_latest_html.py    # 滚动窗口版 generate_html（默认最近 7 天）
├── generate_all_html.py       # 按 all_tickers.txt 逐公司查询
├── generate_all_html_v1.py    # 按事件日期调用 NSAllFormDateList
├── project_config.py          # 本地配置读取与报告输出目录
├── email_config.py            # 邮件配置
├── send_change_email.py       # 有披露变动时发送邮件
├── send_email.py              # 发送固定区间的 HTML 报告（复用 generate_html 的抓取/渲染）
├── send_latest_email.py       # 发送滚动窗口的 HTML 报告
├── send_test_email.py         # 旧版一体化脚本 / SMTP 冒烟测试
├── schedule_email.py          # 本地 schedule 库定时运行入口
├── all_tickers.txt            # 公开的全市场股票清单
├── tickers.example.txt        # 自选股格式示例
├── tickers.txt                # 个人自选股（本地创建，Git 忽略）
├── tickers_config.py          # tickers.txt 加载器 + 归一化（支持 TICKERS_FILE 环境变量）
├── requirements.txt           # 依赖：requests / pandas / beautifulsoup4
├── data/                      # 本地数据，Git 忽略
│   ├── company_lookup.json    # stock_code → sid/cid/corpn 缓存
│   └── previous_data.json     # （旧版）历史数据快照
├── output/                    # 生成的 HTML 报告默认输出目录
└── .github/workflows/
    ├── pages.yml              # 刷新数据、构建并部署 Pages
    └── run_daily.yml          # 可选的 SMTP 测试
```

---

## 依赖

```
requests
pandas
beautifulsoup4
```

安装：

```bash
pip install -r requirements.txt
```

---

## 配置

### 1. 监控股票列表 — `tickers.txt`

首次使用时，将示例复制到项目根目录，再编辑 `tickers.txt`，每行填一个港股代码。已有自选股时，下面的命令会保留原文件。

```bash
cp -n tickers.example.txt tickers.txt
```

`tickers.example.txt` 和 `all_tickers.txt` 会公开。个人名单只写入 `tickers.txt`，也可以用 `TICKERS_FILE` 指向仓库外的文件。

- 代码自动归一化为 5 位零填充格式（`700` 等价于 `00700`）
- 空行和 `#` 开头的行会被忽略
- 行内尾部注释（`00700  # Tencent`）也会被剥离
- 可通过环境变量 `TICKERS_FILE` 指定其他文件路径

加载行为（`generate_html.py` / `generate_latest_html.py`）：

- 不传位置参数 `tickers` 时：默认从 `tickers.txt`（或 `TICKERS_FILE` 指向的文件）加载
- 传了位置参数 `tickers` 时：仅使用命令行传入的代码，不读取配置文件


### 2. 邮件 SMTP

仅生成 HTML 时无需配置邮箱。发邮件时，先在当前终端中设置发件人和 SMTP 授权码。以下命令会逐项提示输入，授权码不会回显。

```bash
printf '发件邮箱 > '
read -r HKEX_EMAIL_SENDER
printf 'SMTP 授权码 > '
read -rs HKEX_EMAIL_PASS
printf '\n'
export HKEX_EMAIL_SENDER HKEX_EMAIL_PASS
```

默认使用 `smtp.163.com` 的 `465` 端口。其他服务商可通过 `HKEX_SMTP_SERVER` 和 `HKEX_SMTP_PORT` 指定服务器及端口。

### 3. 邮件收发人

发件人优先取自 `HKEX_EMAIL_SENDER`，也可以将邮箱地址单独写入项目根目录的 `.email_sender.local`。授权码只从环境变量 `HKEX_EMAIL_PASS` 读取。

默认发送给发件人自己。设置 `HKEX_EMAIL_RECEIVERS` 可指定其他收件人，多个地址用英文逗号分隔。

### 4. 查询日期范围

- **固定区间（generate_html.py）**：命令行参数支持
  - 默认：`start=今年 01/01`，`end=今天`
  - `--start DD/MM/YYYY` / `--end DD/MM/YYYY`
  - `--days N`：按滚动窗口回看 N 天（会覆盖 `--start`）
  - 位置参数 `tickers`：可直接指定单个或多个股票代码（不传则用 `tickers.txt`）
- **滚动窗口**默认回看 7 天。
  - `generate_latest_html.py` 可用 `--days` 指定天数，也可传股票代码。
  - `send_latest_email.py` 用位置参数指定天数，从自选股文件读取代码。
- **全市场**：`generate_all_html.py` 按公开清单逐公司查询，默认今年 1 月 1 日至今天。`generate_all_html_v1.py` 按事件日期查询，默认回看 1 天。

### 5. HTML 输出目录

四个 HTML 脚本优先使用 `-o` 指定的文件。未传 `-o` 时，依次读取环境变量 `HKEX_OUTPUT_DIR`、项目根目录的 `.output_dir.local`（一行目录路径）和默认目录 `output/`。默认目录和配置指定的目录都会自动创建。

```bash
HKEX_OUTPUT_DIR="$HOME/Reports" python3 generate_latest_html.py
```

### 6. 公开仓库的文件范围

Git 只允许提交 `docs/` 内指定的三个 HTML 文件，并忽略本地配置、个人自选股及其副本、`data/`、`output/`、其他生成的 HTML、Python 缓存、`.claude/` 和编辑器配置。缓存与报告可能包含所关注的股票代码和查询结果。上传前请用 `git status --short` 和 `git diff --cached --name-only` 核对文件，避免直接上传整个工作目录。

---

## 运行方式

以下按脚本分组，列出所有参数和典型用法。发邮件前请先按上文配置发件人和 `HKEX_EMAIL_PASS`。

### 1. `generate_html.py` — 生成固定区间 HTML（按公司）

**参数：**
- 位置参数 `tickers`（可选）：空格或逗号分隔的港股代码；不传则从 `tickers.txt` 加载
- `--start DD/MM/YYYY`：起始日期，默认 `今年 01/01`
- `--end DD/MM/YYYY`：结束日期，默认 `今天`
- `--days N`：按滚动窗口回看 N 天（会覆盖 `--start`）
- `-o, --output PATH`：输出 HTML 路径，默认 `OUTPUT_DIR/hkex_di_<start>_to_<end>.html`

```bash
# 默认：从 tickers.txt 加载，今年 1/1 到今天
python3 generate_html.py

# 手动指定起止日期
python3 generate_html.py --start 01/01/2026 --end 11/04/2026

# 滚动窗口（最近 30 天）
python3 generate_html.py --days 30

# 只跑单个公司
python3 generate_html.py 00700

# 多个公司（空格或逗号分隔）
python3 generate_html.py 00700 09988 03690
python3 generate_html.py 00700,09988,03690

# 自定义输出路径
python3 generate_html.py --days 7 -o /tmp/hkex_week.html

# 使用自定义 ticker 列表文件
TICKERS_FILE=/path/to/my_tickers.txt python3 generate_html.py
```

### 2. `generate_latest_html.py` — 生成滚动窗口 HTML（按公司）

**参数：**
- 位置参数 `tickers`（可选）：同上
- `--days N`：回看天数，默认 `7`
- `-o, --output PATH`：输出路径，默认 `OUTPUT_DIR/hkex_latest_<start>_to_<end>.html`

```bash
# 默认：最近 7 天，tickers.txt 全量
python3 generate_latest_html.py

# 只看昨天
python3 generate_latest_html.py --days 1

# 最近 7 天 + 指定公司
python3 generate_latest_html.py --days 7 00700 09988

# 自定义输出文件
python3 generate_latest_html.py --days 7 -o /tmp/hkex_latest.html

# 使用自定义 ticker 列表
TICKERS_FILE=/path/to/my_tickers.txt python3 generate_latest_html.py --days 7
```

### 3. `generate_all_html.py` — 生成全市场 HTML（**按公司 × 全量列表**）

> ⚠ 与脚本名容易误解：虽然叫 `all`，但**抓取方式是逐个公司调用** `NSAllFormList.aspx`（即 `generate_html.py` 的同款 by-company 链路），只是默认 ticker 池从 **`all_tickers.txt`**（全 HK 上市公司清单，约 2000+ 只）加载，而不是日常监控用的 `tickers.txt`。
>
> 如需「按事件日期全市场搜索」（`NSAllFormDateList.aspx`）的轻量模式，请看下一节 `generate_all_html_v1.py`。

**参数：**
- 位置参数 `tickers`（可选）：空格或逗号分隔的港股代码；不传则从 **`all_tickers.txt`** 加载（注意与其他脚本默认 `tickers.txt` 不同）
- `--days N`：按指定天数回看，覆盖 `--start`
- `--start DD/MM/YYYY`：起始事件日期，默认 `今年 01/01`
- `--end DD/MM/YYYY`：结束事件日期，默认 `今天`
- `-o, --output PATH`：输出路径，默认 `OUTPUT_DIR/hkex_di_<start>_to_<end>.html`

```bash
# 默认从今年 1 月 1 日起，按 all_tickers.txt 逐公司抓取
python3 generate_all_html.py

# 指定事件日期区间（仍然逐公司抓全量列表）
python3 generate_all_html.py --start 14/03/2026 --end 14/04/2026

# 最近 7 天（全量公司）
python3 generate_all_html.py --days 7

# 仅跑若干公司（不走全量列表）
python3 generate_all_html.py 00700 09988

# 自定义输出
python3 generate_all_html.py --days 1 -o /tmp/hkex_all_today.html
```

### 3b. `generate_all_html_v1.py` — 全市场 HTML（**按事件日期 × 轻量**）

早期版本，真正的「按事件日期全市场检索」脚本。区别：

| 项 | `generate_all_html.py`（v2 当前版） | `generate_all_html_v1.py`（精简版） |
|---|---|---|
| 抓取方式 | **逐公司** 调用 `NSAllFormList.aspx` | **按日期分页** 调用 `NSAllFormDateList.aspx` |
| ticker 池 | 默认 `all_tickers.txt`（~2000 只） | 无 ticker 池，按日期分页 |
| 是否支持按 ticker 过滤 | ✅ 支持位置参数 `tickers` | ❌ 只做全市场汇总 |
| 请求量 | 高（每公司 1+ 次） | 按返回的记录数分页，每页最多 50 条 |
| 输出内容 | digest + 逐公司 Main Table + Debenture 明细 | digest + 事件日期汇总表（轻量） |
| 依赖 | `generate_html.py` 的完整抓取链 | 仅复用 `_http_get` / `build_digest_rows` |
| 适用场景 | 要完整 by-company 报告 | 只想快速看每天全市场披露头条 |

**参数：**
- `--days N`：指定回看天数，覆盖 `--start`。未指定这两个参数时默认回看 1 天。
- `--start DD/MM/YYYY`：起始事件日期
- `--end DD/MM/YYYY`：结束事件日期，默认 `今天`
- `-o, --output PATH`：输出路径，默认 `OUTPUT_DIR/hkex_all_<start>_to_<end>.html`

```bash
# 默认：最近 1 天全市场事件汇总
python3 generate_all_html_v1.py

# 最近 7 天
python3 generate_all_html_v1.py --days 7

# 指定事件日期区间
python3 generate_all_html_v1.py --start 14/03/2026 --end 14/04/2026

# 自定义输出文件
python3 generate_all_html_v1.py --days 1 -o /tmp/hkex_all_v1.html
```

### 4. `send_email.py` — 发送指定区间邮件（完整 "by company" 报告）

**参数：**
- `--start DD/MM/YYYY`：起始日期，默认 `今年 01/01`
- `--end DD/MM/YYYY`：结束日期，默认 `今天`
- `--days N`：回看天数（会覆盖 `--start`）

```bash
# 默认：今年 1/1 → 今天
python3 send_email.py

# 指定区间
python3 send_email.py --start 01/01/2026 --end 14/04/2026

# 最近 30 天
python3 send_email.py --days 30
```

### 5. `send_latest_email.py` — 发送滚动窗口邮件

**参数：**
- 位置参数（可选）：回看天数的整数，默认 `7`

```bash
# 最近 7 天
python3 send_latest_email.py

# 只看最近 1 天（每日增量推送）
python3 send_latest_email.py 1

# 最近 30 天
python3 send_latest_email.py 30
```

### 6. `send_change_email.py` — 变更监控邮件（有变动才发）

**参数：**
- `--days N`：回看天数，默认 `1`
- `--force-send`：即使窗口内无披露也强制发送

```bash
# 默认：最近 1 天，仅在有变动时发送
python3 send_change_email.py

# 扩大窗口
python3 send_change_email.py --days 7

# 空结果也强制推送（适合每日心跳）
python3 send_change_email.py --force-send
```

### 7. `send_test_email.py` — SMTP 冒烟测试

**参数：** 无。发送一封简单 "hello" 邮件，用于验证 SMTP 配置。

```bash
python3 send_test_email.py
```

### 8. `schedule_email.py` — 本地 schedule 库定时运行

**参数：** 无。每天 `01:26` 本地时间触发 `send_test_email()`（时间硬编码，需要修改请直接编辑脚本）。

```bash
pip install schedule
python3 schedule_email.py
```

### 9. 邮件 SMTP 配置环境变量（`email_config.py`）

所有发邮件脚本共享以下环境变量：

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `HKEX_EMAIL_PASS` | **发送邮件时必填** | SMTP 授权码 / 应用专用密码 |
| `HKEX_EMAIL_SENDER` | `.email_sender.local` | 发件人，发送邮件时必填 |
| `HKEX_EMAIL_RECEIVERS` | 发件人本人 | 收件人，多个地址用逗号分隔 |
| `HKEX_SMTP_SERVER` | `smtp.163.com` | SMTP 服务器 |
| `HKEX_SMTP_PORT` | `465` | SMTP 端口（Gmail 用 `587`） |
| `HKEX_OUTPUT_DIR` | `.output_dir.local` 或项目下的 `output/` | HTML 报告目录 |
| `TICKERS_FILE` | `<项目>/tickers.txt` | 自定义 ticker 清单路径 |

```bash
# 先设置 Gmail 发件地址和对应的应用专用密码
export HKEX_SMTP_SERVER="smtp.gmail.com"
export HKEX_SMTP_PORT="587"
python3 send_latest_email.py 1
```

### 10. 默认值速查表

| 脚本 | 默认天数 | 默认区间 | Ticker 来源 | 输出类型 |
|---|---|---|---|---|
| `generate_html.py` | — | 今年 1/1 → 今天 | `tickers.txt` | HTML 文件 |
| `generate_latest_html.py` | 7 | 最近 7 天 | `tickers.txt` | HTML 文件 |
| `generate_all_html.py` | — | 今年 1/1 → 今天 | `all_tickers.txt`（逐公司抓） | HTML 文件（by-company） |
| `generate_all_html_v1.py` | 1 | 最近 1 天 | —（按事件日期分页） | HTML 文件（轻量汇总） |
| `send_email.py` | — | 今年 1/1 → 今天 | `tickers.txt` | 邮件 |
| `send_latest_email.py` | 7 | 最近 7 天 | `tickers.txt` | 邮件 |
| `send_change_email.py` | 1 | 最近 1 天 | `tickers.txt` | 邮件（仅变动时） |

---

## 已知问题 / 潜在 Bug

Code Review 发现的问题列表。已修复的标 ✅，尚未修复的保留 🔴 / 🟡 / 🟢。

### ✅ 已修复

1. ~~`schedule_email.py` 导入不存在的 `main`~~ → 改为 `from send_test_email import send_test_email`
2. ~~`send_test_email.py` 用 `os.path.exists` 却未 `import os`~~ → 已加 `import os`
3. ~~`send_test_email.py` `__main__` 块非 f-string 却引用 `{datetime.now()...}`~~ → 已删除废弃 `__main__` 代码，改为直接调用 `send_test_email()`
4. ~~`send_test_email.py:213` `fetch_disclosures_via_url` 少传参数~~ → 已随 `__main__` 重写一并删除
5. ~~`send_email.py` 硬编码日期 `01/01/2026 → 11/04/2026`~~ → 改为 `argparse` 支持 `--start` / `--end` / `--days`，默认今年 1/1 → 今天
9. 四个 HTML 脚本共用 `project_config.py`，支持环境变量和本地目录配置。
11. ~~`send_test_email.py __main__` 里 `current_data` 从未填充，`detect_changes` 永远返回 True~~ → 整段废弃代码已删除

### 🟡 仍待处理（中优先级）

6. **`generate_html.py:327`、`send_email.py` 渲染层** — DataFrame `to_html(escape=False)` 不转义 HTML，若披露人姓名、原因字段含 `<`/`>`/`&` 会破坏表格或产生 XSS（邮件场景风险较低但仍建议修）。
   - 修复：改成 `escape=True`，必要时对需要展示链接的列单独处理。

7. **`generate_html.py` / `generate_all_html.py` 的 `lookup_company` URL** — 硬编码了 `scsd=01/01/2024&sced=31/12/2025` 区间；2026 年后新上市公司可能查不到。
   - 修复：改为 `scsd=01/01/<lookback_year>` / `sced=31/12/<current_year>`。

8. **`send_latest_email.py:40-44`** — 用 `sys.argv[1]` 手工解析参数，异常时只 `print warn` 不终止；与其他脚本全部用 `argparse` 的风格不一致，`--help` 不可用。
   - 修复：改用 `argparse`，与 `send_change_email.py` 保持一致。

10. **`company_lookup.json` 缓存的线程安全** — `generate_html.py` / `generate_all_html.py` 在线程池中首次加载缓存时，双检锁模式里第二次检查没在锁内做，理论上可能两个线程都从磁盘读一次（小概率、无正确性影响）。
    - 修复：将 `if _lookup_cache is None` 的第二次判断也放进 `with _cache_lock:` 内。

### 🟢 仍待处理（低优先级）

12. **SMTP 连接** — 所有 `smtplib.SMTP_SSL(...)` 没有设置 `timeout`，网络卡时会无限挂起。建议统一 `timeout=30`。

13. **裸 `except:` / `except Exception:`** — 部分抓取循环里吞掉所有异常仅打印，掩盖网络错误。建议细化到 `requests.RequestException`。

## GitHub Actions 邮件测试（可选）

`.github/workflows/run_daily.yml` 仅运行 `send_test_email.py` 发送一封 “hello” 测试邮件，默认关闭。该任务不读取股票名单，也不上传报告或缓存。

如需启用，在仓库的 **Settings → Secrets and variables → Actions** 配置以下项目。

1. 在 **Secrets** 添加 `HKEX_EMAIL_SENDER` 和 `HKEX_EMAIL_PASS`。可选的 `HKEX_EMAIL_RECEIVERS` 用于指定收件人。
2. 在 **Variables** 将 `ENABLE_DAILY_EMAIL` 设为 `true`。任务仅在默认分支运行，计划时间为每日北京时间 08:00（UTC 00:00），也可手动触发。

如需关闭，将 `ENABLE_DAILY_EMAIL` 设为 `false` 或删除该变量。将来若要让 Actions 按自选股监控，可将名单保存为 `HKEX_TICKERS` Secret，由工作流在运行时写入临时文件，再用 `TICKERS_FILE` 指向该文件。当前测试任务未接入此功能。

---

## 核心函数说明

| 函数 | 模块 | 作用 |
|---|---|---|
| `load_tickers(path=None)` | `tickers_config` | 从 `tickers.txt` 读取并归一化 ticker 列表 |
| `lookup_company(stock_code)` | `generate_html` | 查询 / 缓存 stock_code → sid/cid/corpn |
| `fetch_disclosures_via_url(...)` | `generate_html` | 抓取并解析单只 ticker 的 Main Table + Debenture 明细 |
| `fetch_digest_entries(tickers, start, end)` | `generate_html` | 批量并发抓取（线程池） + 汇总 digest |
| `generate_html_report(tickers, start, end, output_path)` | `generate_html` | 写出完整的 HTML 报告文件 |
| `build_email_html(tickers, start, end)` | `send_email` | 构建带 inline CSS 的邮件 HTML body |
| `send_html_email(html_body, subject)` | `send_email` | 通过 SMTP 发送 HTML 邮件 |
| `save_lookup_cache()` | `generate_html` | 将 `company_lookup.json` 缓存写回磁盘 |

---

## 缓存说明

`data/company_lookup.json` 缓存了每个港股代码对应的 HKEX 内部 `sid` / `cid` / `corpn`。这些 ID 年度内几乎不变，对 2000+ ticker 的批量运行可以把 ~2000 次 `NSSrchCorpList` 请求降为一次磁盘读取。

需要强制刷新时（例如遇到分拆 / 多股类重组）：

```bash
rm data/company_lookup.json
```

---

## 数据来源

- **HKEX DI 查询页（按公司）**：https://di.hkex.com.hk/di/NSAllFormList.aspx
- **HKEX DI 查询页（按事件日期 / 全市场）**：https://di.hkex.com.hk/di/NSAllFormDateList.aspx
- **公司查询页**：https://di.hkex.com.hk/di/NSSrchCorp.aspx / `NSSrchCorpList.aspx`

---

## License

个人项目，未声明 License。
