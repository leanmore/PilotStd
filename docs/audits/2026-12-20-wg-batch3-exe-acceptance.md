# WG 批3 v0.280.0 新 exe 冒烟验收（2026-12-20）

## 交付与发布证据
- 代码 PR #268 单 PR CI：**13 success / 3 skipped / 0 failure**；merged main **`421e81875260a69bbafe707cf1924cf540b1ee0a`**。
- 该 main push CI run `50625750651`：**completed/success，15/15 check-runs success**（version/exe/docker均success）。
- Release **v0.280.0** id `490024730`，published `2026-12-20T12:57:33Z`，draft=false；asset id `910685883` `PilotStd-v0.280.0-win64.zip`，217,385,522 bytes，SHA256 `C973CE4141530ECA38F1672854540A3168F836D66A32A37EC2CB7FD43D7F28A0`。用户浏览器下载副本与独立下载字节一致；解压 `PilotStd.exe` 218,164,563 bytes。
- 在全新隔离目录 `C:\Temp\wg280-smoke\app` 运行，生成隔离 `app\data\pilotstd.db`（不碰生产库）；真实启动 `startup_self_check.json` **ok=true**，schema **v94**，无新表/无迁移。

## 隔离种子与真实 GUI 结果
- 种子（合成）：file_index四状态各1；公告3条/记录3条（含声明3实际2和无声明NULL组）、收藏1、查询历史1；task_queue download 4行（failed network、skipped、success、坏JSON running）。仅写隔离DB。
- **WG-10 下载队列（01/02图）**：工具菜单“下载队列”独立Dialog实际打开；全量摘要显示总计5/running1/failed2/skipped1/success1/可重试失败2/异常负载1；表格保留坏JSON行（raw broken payload），success与skipped分列；选中失败行详情显示状态/标准号/错误/原因码/重试/下次时间/路径和payload_valid。页面只有刷新/筛选/关闭，无取消/重试/删除按钮。启动时既有下载自动重试对1条种子失败任务新增1条失败记录，故5而非种子4；这是应用既有自动行为，不是WG-10写操作。
- **WG-09 首页/仪表盘（03/04图）**：工具菜单打开固定只读Dialog；标准四卡1/1/1/1合计4；公告3/记录3/已匹配2/今日新增3/待解析1/失败0，对账差异1、已检查1、无声明未检查1；下载全量5；查询历史1批、最近查询时间、收藏1；六个快捷入口、快照时间、只读说明。点击“公告管理（含统计/对账）”真实打开既有公告管理（04图），无启动页替换。
- **WG-11 公告管理第三tab（05图）**：前两页保持（公告列表3条收藏★1）；第三“统计/对账”实际显示四卡3/3/2/3、来源GB1/2 HB2/1 DB0/0、有效解析completed/pending/failed 2/1/0、最近更新时间；覆盖文案显式“已检查1组，无声明未检查1组，声明/实际不一致1组。0条不一致不等于全部对平。”；差异表A-280 declared3 actual2 diff-1。读取只读、无缓存/抓取/修复。
- 关闭两个Dialog回到主窗口后只读核对隔离DB：schema94；favorites (`GB 280-2020`,28011)、history input1/result1、task_queue5 rows状态与原+自动重试行一致；未发现三个只读页新增/修改统计表。

## 结论与边界
- **新 exe 一次冒烟 PASS**：WG-11第三tab、WG-10独立只读队列、WG-09本机首页均真实运行；此前源码后端7+真实Qt GUI3+WG07旧映射回归1组合11 passed。
- 本验收是新exe隔离合成种子冒烟，不代表生产用户库/真实网络下载；未新增写操作。`.png`与`acceptance.json`、`startup_self_check.json`同目录留痕。
