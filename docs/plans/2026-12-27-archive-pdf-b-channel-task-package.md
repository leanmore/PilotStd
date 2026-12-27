# 任务包 · 归档 PDF B 通道（只读文本索引）落地

- 日期：2026-12-27
- 状态：**任务包已开（待实现）**；B 为默认落地路径（原文件不动，不依赖增量写入器/字体嵌入）
- 依据：方案 v1.16、契约 v0.3（`archive_pdf_text_index`/lineage/状态模型已具备）；schema v101 骨架已提交（55fef0ea）
- 边界：不改归档 PDF、不引入 PyMuPDF 生产依赖；不写真实库/DB/配置；先开发机测试库，后按实例验证。

## 1. 目标

对签名、受保护（可读/权限允许）、A 预检失败降级以及其他不进入 A 的 PDF，**原文件完全不动**，只读抽取已有文字/必要 OCR，写入本地文本索引，供现有检索入口合并展示；记录原始/当前身份（相同，B 不改文件）与结果/索引状态。

## 2. 当前底座与起点

- 已具备：`archive_pdf_lineage/job/attempt/page_result/text_index` 五表（v101）；三维度/状态迁移白名单/ULID/job_key；契约 v0.3。
- 已具备的验证资产：阈值 v2 的正文行抽取/清洗/覆盖率方法（`body_text_line_union_v2`）；冻结 30 PDF/630 页样本；guard 3 签名 + 2 加密。
- 尚无：B 的文本抽取服务、文本索引写入/查询、检索接入、状态机编排；本批不写生产代码。

## 3. 第一实现切片（建议）

1. **B 文本采集（只读）**
   - 用现有 `pypdf` 抽已有文字；仅当页面无有效文字层时用现有 `pypdfium2` 渲染 + `RapidOCR`（或后续选定的本地 OCR）取文字；不引入 PyMuPDF 到生产。
   - 复用阈值 v2 的页眉/页脚/重复行/页码清理与正文行统计；记录逐页 `page_result`（`HAS_TEXT/OCR_REQUIRED/EXEMPT/EXEMPT_BLANK`、`exempt_reason`、`ocr_status`、`indexed`、错误）。
   - 只读打开；对签名/加密文件**检测即拦截**（不尝试修改）；guard 样本 SHA 前后必须不变；A 尝试数=0。
2. **文本索引写入**
   - 写入 `archive_pdf_text_index`（lineage_id、current_sha256、page_no、text、index_version、config_snapshot_hash、indexed_at）；文本可按页/段存，不存 PDF 字节。
   - 状态：`INDEXED/PARTIALLY_INDEXED/FAILED/NOT_INDEXED/NOT_NEEDED`；`BLANK` 页不写入无意义索引；空白页不计入搜索覆盖。
3. **B 作业/状态**
   - 归档完成后异步入队（不阻塞归档）；B 只用只读任务；`result_type=B`；`final_status/ index_state` 遵守契约合法组合；重试只增 attempt。
4. **检索接入（后续同批/下一批）**
   - 复用现有检索入口，不新建独立页面；本地/外部结果分开标记；基本去重；片段/命中标识/历史未索引提示/权限沿用现有体系；入口选型在接入前定。
5. **历史范围**：第一版仅新归档/新处理文件；历史全文回填另立项，UI 提示历史未索引。

## 4. 验收

- B 不修改输入 PDF：源 SHA 前后一致（对 guard/样本验证）；A 尝试数=0；
- 签名/加密/权限不允许 → 正确跳过/路由；空白页 `EXEMPT_BLANK` 单列、非空白 OCR 0 行不豁免；
- 有文字层/扫描页都能得到文本索引（在允许的样本范围内）；复制/搜索的文本与索引一致；无密钥/原文泄露到日志；
- 索引状态/失败原因可追溯；重试幂等；不阻塞归档主流程；
- 仅临时/测试库验证；不写真实库/DB；不进生产。

## 5. 不在本批

不写 A 写入器、不做 PyMuPDF 生产化、不做字体嵌入/子集化（A 另行）、不做真实库/历史回填/生产部署。
