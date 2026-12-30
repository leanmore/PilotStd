# 隐私/凭据/OCR 扫描（P3-05）

- 范围：`ev/` + `2026-12-30-screen-reader/` + `2026-12-30-web-locale-live/` 全部文本证据 + 4 份收口/调研 plan 文档；排除 `privacy-scan/` 与 `evidence-review-signoff.md` 自身。
- 最终结果（2026-12-30）：302 个文本文件；真实桌面账号名 0、Bearer/私钥/Fernet 密钥 0、`desktop actor installed` 行 0；OCR 片段探针 150 个 0 命中；`C:\Users\` 11 处与 `JWT_SECRET`/`SUPERUSER_PASSWORD` 2+2 处均为占位符/扫描词/变量引用（无字面值）。详见 `privacy-scan-result.json`。
- 图片复核：Win 本地命中截图片段列黑块遮挡；Web 截图片段列 mask；PDF 仅工具栏裁图；2026-12-30 新增 SumatraPDF/Edge 实际窗口截图按用户确认保留公开标准样例页（页 1/4）、Narrator 语音回顾仅控件朗读、web-locale 截图 `.user-tag` mask；见 `../evidence-review-signoff.md`。
- 结论：PASS（无真实凭据/账号/OCR 正文或片段入仓）。
- 原始日志（含真实桌面账号名）仅在 `C:\Temp` 临时根，未复制入证据；临时口令/JWT 仅在临时根，不入证据。
