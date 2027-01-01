# 模块：项目//_常量脚本
# 工作表列定义常量（从_混入脚本提取，_混入脚本即将删除）

WORK_COLUMNS = [
    "序号",
    "工作状态",
    "标准编号",
    "标准名称",
    "生效状态",
    "替代标准",
    "发布日期",
    "实施日期",
    "发布部门",
    "采标",
    # 数据键用英文（仅作导出/行字典键），展示名走 `col_input_kind` 三语文案
    "input_kind",
]
WORK_COLUMN_KEYS = [
    "col_seq",
    "col_work_status",
    "col_std_number",
    "col_std_name",
    "col_effect_status",
    "col_replaces",
    "col_publish_date",
    "col_impl_date",
    "col_responsible_dept",
    "col_adopted",
    "col_input_kind",
]
TOGGLEABLE_COLS = [4, 5, 6, 7, 8, 9, 10]
# 「输入形态」列下标（B1）：number/mixed_with_name/name_only/unrecognized 的三语文案
COL_INPUT_KIND = 10
# 业务日期列下标（GOV-10 约定）：与 WORK_COLUMNS 列顺序一致；显示期按当前语言格式化，
# 单元格 UserRole 保留原始值供导出/项目保存/切语言重绘。
COL_PUBLISH_DATE = 6
COL_IMPLEMENT_DATE = 7  # 与 WORK_COLUMNS 顺序一致：发布日期列 6、实施日期列 7
WORK_DATE_COLS = (COL_PUBLISH_DATE, COL_IMPLEMENT_DATE)
