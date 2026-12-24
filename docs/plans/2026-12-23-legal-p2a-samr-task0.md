# P2-A Task 0：国家市场监督管理总局（SAMR）真实取证与来源决策

> 2026-12-23 00:10（Asia/Shanghai）｜ 状态：**可用，不换候选**（首期试点按用户指定 SAMR）
> 基线：`feat/legal-compliance-p1` HEAD `1db49b9b`（schema 98）｜ 只做只读公开入口，低速、留痕、不绕验证码/登录。
> 证据：`docs/audits/evidence/2026-12-23-legal-p2a/live-samr-result.json`。

## 1. 结论

**SAMR 官网可访问、四个官方栏目可枚举、详情/正文可解析；A0 通过，不需要按候选次序换部委。**
选用 `www.samr.gov.cn` 官方“政务 > 政府信息公开 > 政策 > 规章/行政规范性文件”四个静态栏目作为来源；每个官方栏目是独立 `source_site`（独立 run/state/生成号）：

| source_site | 官方栏目 | 实测 count（2026-12-23 00:17） | pageId |
|---|---|---|---|
| `samr_gz_zjh` | 规章·总局组建后制定 | 128 | `2d373319375346bcac7595202c75f9f8` |
| `samr_gz_zjq` | 规章·总局组建前制定 | 107 | `8e50033366ea45da85de522ae76ac53b` |
| `samr_gz_lhzd` | 规章·参与联合制定 | 45 | `e43c3cf1470a4fa194ebaa6404382c5d` |
| `samr_normative` | 行政规范性文件 | 336 | `36b81d9f762e4de98b08284a80d473cc` |

count 为运行期动态值，不写死为常量/承诺；A0 时点为 128/107/45/336。

## 2. 列表入口（真实取证）

- 页面：`https://www.samr.gov.cn/zw/zfxxgk/zc/{gz/zjh|gz/zjq|gz/lhzd|xzgfxwj}/index.html`。
- 页面内容由官方 CMS unit API 生成（GET）：
  `https://www.samr.gov.cn/api-gateway/jpaas-publish-server/front/page/build/unit`
  query：`parseType=bulidstatic&webId=29e9522dc89d4e088a953d8cede72f4c&tplSetId=5c30fb89ae5e48b9aefe3cdf49853830&pageType=column&tagId=当前内容&editType=null&pageId=<栏目pageId>&paramJson={"pageNo":N,"pageSize":50,"search":"{}"}`。
- 实测 `pageSize=50` 返回 50 行；`pagination.count` 给出精确总数、`pageNo` 回显页码；`pageNo*pageSize >= count` 即末页。**有精确 total、页码分页，不需要 cursor_json / total_known（A1 不改 schema）。**
- 列表行：`div.gzbt > a` 给标题与详情相对 URL（`art_<hex>.html`）；`div.gzzy` 给文号或规章公布令/施行日期；`ul > li.gzxz` 给“下载文字版/pdf版”附件链接（`cms_files/filemanager/...`）。无发布日期字段。
- 单源真实 CLI 小样本：`samr_gz_zjh` page_size=50 共 3 个列表页、128 行；`samr_normative` 共 7 个列表页、336 行；两次运行共 12 请求（4+8），1 QPS、临时库、`--max-jobs 1`，各完成 1 个 job 后 paused（exit 2），无失败。

## 3. 详情/正文入口（真实取证）

- 规章详情例：`https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2026/art_9689e028f05248feacedbe564cb828c8.html`
  - `<meta name="PubDate" content="2026-12-04 11:56">`、`<meta name="ArticleTitle">`、`<title>`。
  - 正文为详情页 `<div class="Three_xilan_07">` 中 `p.gztz` 之后的 `<p>` 段落；实测 17 条“第X条”。`p.gztz`：`（2026年10月30日国家市场监督管理总局、中华人民共和国财政部令第131号公布 自2027年1月1日起施行）` → 可提发文机关、公布日期原文、生效日 `2027-01-01`。
  - 附件：`.../attach/202611/....doc?fileName=..`、`....pdf?fileName=..`。
- 规范性文件详情例：`https://www.samr.gov.cn/zw/zfxxgk/zc/xzgfxwj/art/2023/art_59300a33ea12452590ed2d6115823e34.html`
  - `<meta name="PubDate" content="2024-05-07 09:56">`；正文在 `<div class="gfxwjcontent">` 的 `<p>` 中；实测 29 条“第X条”；文号 `国市监认证发 〔2023〕22号`。
  - 附件同时有 `.docx` 与 `.pdf`（官方文件文字版/pdf版链接）。
- 正文解析：官方详情 HTML 段落 → `parse_text_clauses`（与 DOCX 共用条号/章/续段/回退规则）；`第X条` 与正文同一文本节点时补空格后识别。HTML 为官方正文载体；附件 URL/文件名写 `meta_json`，不伪造条款。
- 早期探测（只读、少量）发现另一官方入口 `sjfg.samr.gov.cn`“市场监管法律法规规章数据库”：`getLawStore.do` 可列 289 条规章；`queryLawByLawId.do` 给元数据/PDF，`timeValid` 字典 `2001=现行有效 / 2002=尚未生效`。该库用作 A6 有效性目录；主抓取仍用静态栏目（正文为 HTML，稳定、可读）。其 PDF 正文解析不作为主路径。
- 无登录、无验证码、无 JS 执行依赖；仅官方公开页面/接口与公开附件。

## 4. 来源口径与边界

- `doc_type`：规章栏 → `部门规章`；行政规范性文件 → `部门规范性文件`。
- `source_doc_id`：`art_<hex>`（从官方 URL 提取稳定 ID）；无则 URL 路径哈希，不用标题单独当键。
- `source_url`：官方详情页绝对 URL；`doc_no`：官方 `gzzy/gztz` 原文；`issuing_authority`：规章从 `gztz` 的“...令第N号”前提取，规范性文件默认国家市场监督管理总局（联合发文机关保留在标题/meta；不编造）。
- `publish_date`：详情 `PubDate` 日期部分；`effective_date`：`gztz/正文` 中 `自YYYY年M月D日起施行`。
- **有效性**：静态栏目无机器可读现行状态 → `validity_status=待确认`、`evidence_level=L1`；不因页面仍在/发布日期早推断现行。A6 另用 `sjfg` 官方规章目录按标题唯一匹配回写；无匹配/冲突/未知码保持待确认（实测现有样本《涉企收费违法行为处理办法》未唯一匹配，保持待确认）。
- **增量**：列表无日期，故 incremental 仅对本地缺失行入 job，由详情 `PubDate` 按窗口后过滤；窗口外只 skipped 不落库。旧文档在列表被看见只刷 `list_at`，不重抓细节；全量/初次必须完整枚举。缺日期的新行不能猜进窗口（skipped）。
- 请求预算：`SourceHttp` 复用 `legal_daily_budget`（scope=all）、每响应 `legal_source_snapshot`、1 QPS、429/5xx/网络有界退避；日预算耗尽→paused(daily_cap)保留 next_page 可续。不绕过访问控制。
- 观察边界：页面/API 可能改版；cms 页面 `pageSize` 实测 50 可用；count 动态；静态规章栏目无状态字段（仅 A6 目录补）；目录标题匹配可能漏/冲突，全部保持待确认；未全量抓 616 篇（开发只做小样本）；未验证长跑。

## 5. A0 结论

- 来源可用：SAMR 官方四栏目（`www.samr.gov.cn`）与规章有效性目录（`sjfg.samr.gov.cn`）均可达。
- A0 输出：本文件 + `live-samr-result.json`（12 requests、2 docs、17/29 clauses、paused max_jobs） + `validity-enrich-real-result.json`（目录成功、未匹配保持待确认）。
- 后续 A1–A8 实现与验证见 `docs/audits/evidence/2026-12-23-legal-p2a/README.md` 与 `docs/plans/2026-12-21-legal-compliance-p2a-task-package.md`。
