# 格之格·豫采雷达 · 河南办公集采情报站

面向格之格河南办事处新品类业务，只聚合办公用品、激光/多功能打印机、打印机与复印机耗材、复印纸相关的公开招投标公告，自动提取采购单位、预算、采购需求、截止时间、联系人与中标企业，标注公告中的格之格/奔图品牌提及，按跟进优先级评分，并生成可共享的静态数据站点。

> 当前版本是可直接运行的真实 MVP：已完成抓取、清洗、入库、评分、站点生成、浏览器验证与公开部署。  
> 覆盖范围：河南省级政府采购公告（覆盖全省采购单位）+ 郑州、南阳公共资源交易。其他地市可按文末方式扩展。

## 1. 它能产出什么

- **项目库**：仅保留办公用品、打印机、耗材、复印纸相关公告，支持按地区、优先级、品类、品牌提及、关键词、截止时间筛选。
- **精细化筛选**：标题/正文命中办公集采关键词才进入项目库；办公家具、电脑、网络工程、医疗设备等非目标品类自动过滤。
- **品牌标注**：公告出现格之格/G&G 或奔图/Pantum 时，在列表和详情页标注，并保留原文上下文片段。
- **跟进优先级**：0–100 分，分为高 / 中 / 低。评分维度包括品类相关度、品牌提及、预算规模、截止时间、联系信息、需求完整度与区域。
- **字段解析**：采购单位、代理机构、预算金额、项目编号、采购方式、投标截止、联系人、电话、采购需求、中标企业。
- **企业画像**：仅基于办公集采中标记录，统计中标次数、累计金额、活跃地区、主要品类、关注度与中标记录。
- **数据导出**：`site/data/projects.csv`（含品类、品牌提及、机会提示）、`projects.json`、`companies.json`。
- **可视化**：公告趋势、地区分布、优先级结构、办公品类分布、高优先级商机、中标企业榜。
- **通知**：可选飞书群机器人推送本轮摘要。
- **可选 AI 解读**：配置大模型 API 后，对高优先级项目生成 80 字摘要与合作切入点。

## 2. 目录结构

```
henan-bid-radar/
├── config/
│   ├── sources.json          # 数据源、分类、回溯天数
│   └── profile.json          # 能力关键词、重点城市、预算阈值
├── src/
│   ├── adapters.py           # 河南省政府采购网关键词搜索 + Epoint 交易中心适配器
│   ├── focus.py              # 办公品类识别、格之格/奔图品牌标注与业务提示
│   ├── extract.py            # 采购人/预算/需求/联系人/中标企业提取
│   ├── scoring.py            # 办公集采相关度与跟进优先级评分
│   ├── store.py              # SQLite 入库、增量缓存、去重
│   ├── site_builder.py       # Jinja2 静态站生成
│   ├── enrich.py             # 可选大模型解读
│   └── notify.py             # 可选飞书通知
├── templates/                # 页面模板与样式
├── scripts/run.py            # 一键运行入口
├── scripts/reclassify.py     # 历史数据重新分类入口
├── data/bids.db              # 增量数据库（建议随仓库提交）
├── .github/workflows/update.yml
└── requirements.txt
```

## 3. 本地运行

环境要求：Python 3.10+，能访问目标网站。

```bash
cd henan-bid-radar
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 全量运行（读取 config/sources.json 的 lookback_days）
python3 scripts/run.py

# 只抓最近 3 天，不调用大模型、不发通知
python3 scripts/run.py --days 3 --no-llm --no-notify

# 本地预览
cd site && python3 -m http.server 8000
# 打开 http://localhost:8000/
```

首次运行会抓取近 45 天公告；之后每次运行复用已缓存的公告正文，只请求新公告，减少对目标网站的压力。

## 4. 环境变量

复制 `.env.example` 为 `.env`：

```bash
cp .env.example .env
```

| 变量 | 必填 | 说明 |
|---|---|---|
| `MASK_CONTACT` | 否 | 默认 `1`，手机号脱敏为 `138****1234` |
| `REQUEST_DELAY` | 否 | 请求间隔秒数，默认 1.2 |
| `LLM_API_KEY` | 否 | OpenAI 兼容接口密钥；不填则只用规则评分 |
| `LLM_BASE_URL` | 否 | 默认 `https://api.deepseek.com/v1` |
| `LLM_MODEL` | 否 | 默认 `deepseek-chat` |
| `LLM_TOP_N` | 否 | 每轮最多解读多少条高优先级 |
| `FEISHU_WEBHOOK` | 否 | 飞书群机器人 Webhook |
| `PUBLIC_BASE_URL` | 否 | 站点地址，用于通知附链接 |

## 5. 部署到 GitHub Pages（推荐，免费）

### 5.1 创建仓库并推送

```bash
cd henan-bid-radar
git init
git add .
git commit -m "feat: 河南招投标情报站"

# 已安装 GitHub CLI 时：
gh repo create henan-bid-radar --public --source=. --remote=origin --push
```

也可以先在 GitHub 网页新建空仓库，再执行：

```bash
git remote add origin https://github.com/<你的用户名>/henan-bid-radar.git
git branch -M main
git push -u origin main
```

### 5.2 开启 Pages

仓库 → **Settings → Pages → Build and deployment → Source** 选择 **GitHub Actions**。

### 5.3 配置可选变量

```bash
gh secret set LLM_API_KEY --body "sk-xxxx"
gh secret set FEISHU_WEBHOOK --body "https://open.feishu.cn/open-apis/bot/v2/hook/xxxx"
gh variable set PUBLIC_BASE_URL --body "https://<你的用户名>.github.io/henan-bid-radar/"
```

不配置这些也能正常运行，只是没有 AI 解读和飞书通知。

### 5.4 手动触发一次

仓库 → **Actions → 河南招投标情报更新 → Run workflow**。

首次成功后，访问：

```
https://<你的用户名>.github.io/henan-bid-radar/
```

### 5.5 定时策略

工作流已内置（UTC 时间，已换算为北京时间）：

- `30 0-9 * * 1-5`：周一至周五 08:30–17:30，每小时一次。
- `0 10 * * 1-5`：周一至周五 18:00。

GitHub 的定时任务可能延迟数分钟；这是平台调度特性，不影响数据正确性。

为避免每小时提交 3MB 数据库导致仓库膨胀，工作流使用 GitHub Actions Cache 在工作日各轮次之间传递 `data/bids.db`，只在每天 18:00（以及手动触发）提交一次数据快照。若缓存被平台清理，会自动回退到最近一次提交的数据库，再增量补齐。

> 仓库连续 60 天无提交时，GitHub 可能暂停定时工作流；每日一次的数据提交可保持仓库活跃。

## 6. 部署到国内服务器（更稳的抓取方案）

如果 GitHub Actions 所在网络访问河南站点不稳定，建议抓取放国内服务器、站点仍用 GitHub Pages。

```bash
# Ubuntu 服务器
sudo apt update && sudo apt install -y python3 python3-pip git
git clone https://github.com/<你的用户名>/henan-bid-radar.git /opt/henan-bid-radar
cd /opt/henan-bid-radar
pip3 install -r requirements.txt
mkdir -p logs

# crontab -e
30 8-17 * * 1-5 cd /opt/henan-bid-radar && /usr/bin/python3 scripts/run.py >> logs/run.log 2>&1
0 18 * * 1-5   cd /opt/henan-bid-radar && /usr/bin/python3 scripts/run.py >> logs/run.log 2>&1
```

服务器可以作为中转：运行后将 `site/` 同步到对象存储 / GitHub Pages / Vercel。

## 7. 增加更多地市

郑州市、南阳市使用同一套 Epoint 全文检索接口。新增城市时，在 `config/sources.json` 的 `epoint_sites` 中追加一项：

```json
{
  "enabled": true,
  "name": "XX市公共资源交易中心",
  "city": "XX市",
  "base": "https://xxggzy.xx.gov.cn",
  "cnum": "001",
  "page_size": 50,
  "categories": [
    { "code": "004001", "name": "建设工程招标公告", "type": "tender" },
    { "code": "005001", "name": "政府采购采购公告", "type": "tender" },
    { "code": "004003", "name": "建设工程结果公示", "type": "award" },
    { "code": "005003", "name": "政府采购结果公告", "type": "award" }
  ]
}
```

`cnum` 与分类号因站点而异，确认方法：

1. 打开该站「招标公告」列表页，查看页面源码中的 `categorynum`。
2. 打开站点 `/js/common.js` 或 `/js/transaction.js`，查找 `fullsearchCnum` 或 `SITE_CNUM_MAP`。
3. 用浏览器开发者工具查看列表请求的 POST 载荷，核对 `cnum` 与 `condition.equal`。

如果站点不是 Epoint 架构，需要按 `src/adapters.py` 的 `HenanProcurementAdapter` 写一个新适配器，返回同样的字段结构即可。

## 8. 评分与字段口径

评分满分 100，仅对招标/采购公告评分：

| 维度 | 分值 | 规则 |
|---|---|---|
| 预算规模 | 25 | ≥500 万满分，≥100 万 20 分 |
| 时间窗口 | 20 | 距截止 ≥7 天满分，已截止 0 分 |
| 联系信息 | 15 | 联系人与电话都有满分 |
| 需求完整度 | 15 | 正文和采购需求越完整分越高 |
| 能力匹配 | 15 | 命中 `config/profile.json` 关键词 |
| 公告类型 | 10 | 招标/采购公告 |
| 区域偏好 | 10 | 命中 `preferred_cities` |

等级：高 ≥70，中 45–69，低 <45。

**重要**：默认能力关键词较宽泛，请把 `config/profile.json` 改成你的真实业务关键词、重点城市和预算阈值，评分才真正代表“与你公司的匹配度”。

## 9. 数据与合规

- 仅抓取公开公告，不登录业务系统、不绕过验证码、不抓取非公开数据。
- 请求间隔默认 1.2 秒，已缓存正文，避免重复请求。
- 页面默认对手机号脱敏；公开传播联系人信息前请确认符合《个人信息保护法》与平台规则。
- 公告可能变更、延期或撤销，结构化字段存在识别误差，投标前必须以原公告和采购文件为准。
- 建议将该站作为内部商机工具，或部署在需要登录的私有环境；不建议公开传播含联系方式的完整数据。

## 10. 自动化任务提示词（可直接粘贴到 Trae 定时任务）

```text
你是一个招投标情报运营助手。请在当前工作区维护「豫采雷达」项目，按以下流程执行：

1. 进入项目目录 /workspace/henan-bid-radar，执行 python3 scripts/run.py。
2. 只抓取公开公告，遵守目标网站访问频率限制；不得登录业务系统、不得绕过验证码、不得编造或补全公告未披露的信息。
3. 执行完成后读取 data/last_run.json，检查每个数据源是否成功；若有失败，记录失败源与原因，不要用虚假数据填充。
4. 校验 site/index.html、site/projects.html、site/companies.html、site/about.html 已生成，并确认项目详情页与企业详情页数量大于 0。
5. 如配置了 FEISHU_WEBHOOK，则发送本轮摘要；否则只在会话中汇报。
6. 汇报格式：
   - 数据源状态（每个源：成功/失败、抓取条数）
   - 本轮入库：招标公告数、结果公告数、识别中标企业数
   - 高优先级 TOP5：项目名称、采购单位、地区、预算、截止时间、评分
   - 异常与建议（字段缺失、站点访问失败、需要人工核对的项）
7. 不要修改抓取规则、评分规则和页面模板，除非我明确要求。
```

对应定时：周一至周五 08:30–18:00，每小时执行一次（Trae 定时任务使用 cron `30 8-17 * * 1-5`，18:00 的收尾可由 GitHub Actions 执行）。

## 11. 技术选型说明

| 环节 | 方案 | 说明 |
|---|---|---|
| 抓取 | Python `requests` + `BeautifulSoup` | 轻量、可控、易扩展；Epoint 站点直接调用公开检索接口 |
| 存储 | SQLite | 单文件、零运维、支持增量与去重 |
| 解析 | 正则 + HTML 表格 | 预算、联系人、截止时间等结构化提取；表格优先，文本兜底 |
| 评分 | 规则引擎 | 可解释、稳定、零成本；阈值可配置 |
| AI（可选） | DeepSeek / 通义千问 / 豆包等 OpenAI 兼容模型 | 只对高优先级项目做摘要与切入点，控制成本 |
| 站点 | Jinja2 静态生成 + ECharts | 无后端、加载快、可直接托管 |
| 定时 | GitHub Actions / 国内服务器 cron | 工作日每小时同步 |
| 通知 | 飞书群机器人 Webhook | 可替换为企业微信、钉钉 |

## 12. 常见问题

**Q：某数据源抓取失败怎么办？**  
先看 `data/last_run.json` 的 `sources` 字段。常见原因是站点临时限流或 403。等待几分钟重试；若持续失败，检查是否需要更新分类号或改用国内服务器运行。

**Q：为什么有些公告没有预算/联系人？**  
不同网站模板差异很大，部分公告正文确实未披露，或字段在附件中。系统不会编造，页面会显示“公告未明确”。

**Q：如何导出 Excel？**  
直接打开 `site/data/projects.csv`（UTF-8 BOM，Excel 可正常识别中文），或用 `pandas.read_csv` 读取后另存为 xlsx。

**Q：如何改成每天固定一次？**  
把 `.github/workflows/update.yml` 的 cron 改为 `30 0 * * 1-5`（北京时间 08:30），删除第二条 cron 即可。
