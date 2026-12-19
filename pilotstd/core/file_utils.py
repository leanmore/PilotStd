# 项目/核心/_工具脚本—文件工具：路径截断、安全移动/复制、文件名清理
# _改为先复制到临时文件再原子替换，防止跨文件系统移动中断导致数据丢失

import logging
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from typing import Optional

from .std_number_format import format_standard_number

logger = logging.getLogger(__name__)

# 路径上限260字符，保留20字符给系统追加的后缀（如"."、"(1)"）
MAX_PATH_LENGTH = 240


def sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符（Windows），不去除 Unicode 中文。"""
    forbidden = r'[<>:"/\\|?*]'
    return re.sub(forbidden, "", name).strip()


# 文件名中的垃圾推广后缀关键词——匹配到则截断丢弃
GARBAGE_SUFFIX_KEYWORDS = [
    "海川化工论坛",
    "原创力文档",
    "道客巴巴",
    "豆丁网",
    "百度文库",
    "人人文库",
    "淘豆网",
    "文档之家",
    "文档分享",
    "免费文档",
    "下载中心",
    "资料共享",
    "maxwid",
    "doc88",
    "docin",
]


def normalize_std_filename(filename: str) -> str:
    """文件名前置清洗，全链路统一入口。

    按顺序执行：HTML标签剥离 → Unicode 斜杠归一化 → 全角转半角 →
    缺斜杠还原 → 方括号/特殊符号清理 → 垃圾后缀截断 → 多余空格压缩。
    返回清洗后的文件名字符串（不含扩展名处理，由调用方负责）。
    """
    # 0.网页标签剥离：防止<>/<>/<>等导致解析失败或123
    filename = re.sub(r"<[^>]+>", "", filename)

    # 1.斜杠→持续集成/
    for ch in ("∕", "／", "⁄"):
        filename = filename.replace(ch, "/")

    # 2.全角转半角（归一化：全角字母/数字/符号→半角）
    # 预检：若文件名含孤立代理项（+800–+），.
    # 在运行时会触发0000005访问违例，程序的
    # 无法捕获此类内核级崩溃。检测到则跳过归一化。
    import unicodedata

    _has_surrogate = any("\ud800" <= ch <= "\udfff" for ch in filename)
    if not _has_surrogate:
        try:
            filename = unicodedata.normalize("NFKC", filename)
        except Exception as e:
            # 安全降级：保留原始文件名（非代理项导致的异常，罕见但兜底）
            logger.debug("NFKC normalize failed, keep original filename: %s", e)

    # 3.缺斜杠还原（→/,→/,数据库22→数据库22/等）
    # 在步骤1之后执行：如果文件名本来就有/，步骤1已处理，此正则不会误匹配
    # DB 代号内允许空格（兼容旧归档形态与无空格形态）
    filename = re.sub(r"^(DB\s?\d{2,4})\s?([TZ])(?=\s*\d)", r"\1/\2", filename)
    filename = re.sub(r"^(GB)([TZ])(?=\s*\d)", r"\1/\2", filename)
    filename = re.sub(
        r"^(SH|NB|HG|JB|SY|YB|AQ|CJ|JG|JT|SC|LY|NY|QB|SN|WB|WS|WW|YY|ZB)([TZ])(?=\s*\d)",
        r"\1/\2",
        filename,
    )

    # 4. 方括号/特殊符号 → 空格（保留（）用于语言标签检测）
    filename = re.sub(r"[\[\]【】]", " ", filename)

    # 5. 垃圾后缀截断：匹配 [-_]关键词 模式，截断丢弃
    for kw in GARBAGE_SUFFIX_KEYWORDS:
        pattern = re.compile(r"[\s\-_]+" + re.escape(kw) + r".*$", re.IGNORECASE)
        filename = pattern.sub("", filename)

    # 6. 多余空格压缩
    filename = re.sub(r"\s+", " ", filename).strip()

    return filename


def safe_code_for_filename(logical_code: str) -> str:
    """将逻辑文件代号转为 Windows 安全文件名形式（去除 /）。"""
    code = logical_code.replace("/", "")
    return code


def safe_name_for_filename(name: str) -> str:
    """将 Windows 非法字符替换为全角等效字符，仅用于文件名生成。"""
    replacements = {"/": "／", "\\": "＼", ":": "：", "*": "＊", "?": "？", '"': "”", "<": "＜", ">": "＞", "|": "｜"}
    for char, repl in replacements.items():
        name = name.replace(char, repl)
    return name


def truncate_path(root_dir: str, folder: str, filename: str) -> str:
    """若完整路径超过 MAX_PATH_LENGTH，截断文件名中的名称部分，保留编号和扩展名。"""
    full = os.path.join(root_dir, folder, filename)
    if len(full) <= MAX_PATH_LENGTH:
        return full

    base, ext = os.path.splitext(filename)
    reserve = len(root_dir) + len(folder) + len(ext) + len("...") + 2
    available = MAX_PATH_LENGTH - reserve
    # 目录前缀吃满预算时仍给名称主体保底 10 个字符；否则 available 为 0 时名称会被截成空串、为负时还会按负下标误删尾部。
    # 代价是返回路径可能超过 MAX_PATH_LENGTH=240；这个 10 的下限依据待作者确认。
    if available < 10:
        available = 10
    truncated_name = base[:available] + "..." + ext
    return os.path.join(root_dir, folder, truncated_name)


def hash_file_content(path: str) -> str:
    """计算文件内容指纹（非标准混合哈希）。

    ⚠️ 重要：此函数返回的不是标准 SHA-256！
    算法：≤1MB 全量哈希，>1MB 采样（前 1MB + 末 64KB + 文件大小）。
    全项目所有涉及文件内容指纹的场景（standards 表、file_index 表、
    下载引擎校验等）必须且只能使用此函数。
    🚫 禁止在任何位置直接调用 hashlib.sha256() 计算文件指纹。

    Args:
        path: 文件绝对路径
    Returns:
        128字符十六进制哈希字符串，文件不可读时返回空字符串
    """
    import hashlib

    try:
        file_size = os.path.getsize(path)
    except OSError as e:
        # 返回空哈希是既有契约，但「文件被静默跳过索引/去重」必须留痕（U34 批 1 升为 `warning` 级别）
        # i18n-allow: 内部运维日志
        logger.warning("文件哈希计算失败（getsize）: %s (%s)", path, e)
        return ""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            if file_size <= 1024 * 1024:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            else:
                h.update(f.read(1024 * 1024))
                f.seek(-65536, os.SEEK_END)
                h.update(f.read(65536))
    except OSError as e:
        # 文件被锁定/删除/截断 → 返回空哈希跳过；去重失效会产生重复归档，必须留痕
        # i18n-allow: 内部运维日志
        logger.warning("文件哈希计算失败（读取）: %s (%s)", path, e)
        return ""
    h.update(str(file_size).encode())
    return h.hexdigest()


def _sha256_file(path: str) -> str:
    """计算文件 SHA-256，用于内容去重比对。
    保留旧名向后兼容，实际委托 hash_file_content()。
    """
    return hash_file_content(path)




def _win_long_path(path: str) -> str:
    r"""Windows 长路径（>240）加 `\\?\` 前缀；非 Windows 或短路径原样返回。"""
    if os.name != "nt" or not path:
        return path
    absolute = os.path.abspath(path)
    if len(absolute) < 240 or absolute.startswith("\\\\?\\"):
        return absolute
    return "\\\\?\\" + absolute


def _retry_os(fn, attempts: int = 3, base_delay: float = 0.15):
    """对 Windows 文件占用（PermissionError）做短退避重试；其他 OSError 直接抛。"""
    last: PermissionError | None = None
    for i in range(attempts):
        try:
            return fn()
        # Windows 上文件被同步盘、杀软或另一写者短暂占用时常以 PermissionError 失败，这类错误退避 0.15s/0.3s
        # 重试三次通常能自愈。
        # 其他 OSError（不存在、磁盘满等）不是瞬时占用，直接抛给调用方，避免把真错误拖慢三次。
        except PermissionError as e:
            last = e
            if i < attempts - 1:
                time.sleep(base_delay * (2**i))
    assert last is not None
    raise last


def safe_move(src: str, dst: str, on_exists: str = "skip") -> bool:
    r"""安全移动文件：先复制到目标临时文件，再原子替换，最后删源文件。

    覆盖场景：跨盘符（copy+replace）、Windows 长路径（>240 加 `\\?\`）、
    源/目标被占用（PermissionError 短退避重试）、同一目标并发写（临时文件名含 pid+uuid）。

    on_exists:
        "skip" — 目标已存在时比 SHA-256：相同跳过，不同追加序号 (2)/(3)/...
        "overwrite" — 目标已存在则覆盖
    """
    tmp_dst = ""
    try:
        dst_dir = os.path.dirname(dst)
        if dst_dir:
            os.makedirs(_win_long_path(dst_dir), exist_ok=True)
        src_l = _win_long_path(src)
        dst_l = _win_long_path(dst)

        if os.path.exists(dst_l):
            if on_exists == "overwrite":
                _retry_os(lambda: os.remove(dst_l))
            else:
                if os.path.isfile(src_l) and os.path.isfile(dst_l):
                    if os.path.getsize(src_l) == os.path.getsize(dst_l):
                        if _sha256_file(src_l) == _sha256_file(dst_l):
                            logger.debug("目标已存在且内容相同，跳过: %s", dst)
                            return False
                base, ext = os.path.splitext(dst)
                for n in range(2, 100):
                    alt = f"{base} ({n}){ext}"
                    if not os.path.exists(_win_long_path(alt)):
                        dst = alt
                        dst_l = _win_long_path(alt)
                        break
                else:
                    logger.warning("无法生成唯一文件名(已达99): %s", dst)
                    return False
                logger.info("目标已存在但内容不同，改用: %s", dst)

        if os.path.isfile(src_l):
            import stat

            # 只加写位、保留读位：POSIX 上 chmod(src, S_IWRITE) 会把文件改成 0o200
            os.chmod(src_l, os.stat(src_l).st_mode | stat.S_IWRITE | stat.S_IREAD)

        # 唯一临时文件：并发搬同一目标时不会互相覆盖（固定 .tmp 会被后来的进程截断）
        tmp_dst = f"{dst_l}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        _retry_os(lambda: shutil.copy2(src_l, tmp_dst))
        _retry_os(lambda: os.replace(tmp_dst, dst_l))
        try:
            _retry_os(lambda: os.remove(src_l))
        except PermissionError as e:
            # 源文件被占用（PDF 阅读器等）：回滚刚写入的目标副本，保持“未移动”状态，
            # 由调用方提示用户关闭占用程序后重试；绝不留下重复文件或丢数据。
            # i18n-allow: 内部日志
            logger.warning("源文件被占用，移动失败并回滚目标: %s (%s)", src, e)
            try:
                os.remove(dst_l)
            except OSError as rollback_error:
                # i18n-allow: 内部日志
                logger.error("回滚目标失败（源与目标均保留）: %s (%s)", dst, rollback_error)
            return False
        logger.info("移动成功: %s -> %s", src, dst)
        return True
    except OSError as e:
        if tmp_dst and os.path.exists(tmp_dst):
            try:
                os.remove(tmp_dst)
            except OSError as cleanup_error:
                logger.debug("cleanup tmp file failed (%s): %s", tmp_dst, cleanup_error)
        logger.error("移动失败: %s -> %s, 原因: %s", src, dst, e)
        return False


def safe_copy(src: str, dst: str) -> bool:
    """安全复制文件：自动创建目标目录，目标已存在则跳过。"""
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            logger.warning("目标已存在，跳过复制: %s", dst)
            return False
        shutil.copy2(src, dst)
        logger.info("复制成功: %s -> %s", src, dst)
        return True
    except OSError as e:
        logger.error("复制失败: %s -> %s, 原因: %s", src, dst, e)
        return False


def ensure_long_path(path: str) -> str:
    r"""Windows 长路径支持：添加 \\?\ 前缀（已有则跳过）。非 Windows 原样返回。"""
    if os.name == "nt" and path and not path.startswith("\\\\?\\"):
        return "\\\\?\\" + os.path.abspath(path)
    return path


def strip_long_path(path: str) -> str:
    """去掉 Windows \\\\?\\ 长路径前缀（已有则去掉，没有则原样返回）。非 Windows 不作处理。"""
    if os.name == "nt":
        _prefix = "\\\\?\\"
        if path.startswith(_prefix):
            return path[4:].lstrip("\\")
    return path


# 系统垃圾文件：目录中仅有这些文件时视为空目录，一并清理
_JUNK_FILES = frozenset({"Thumbs.db", "sync.ffs_db", "desktop.ini"})


def is_junk_file(name: str) -> bool:
    """是否为可随空目录一起清理的系统垃圾文件（Thumbs.db、desktop.ini、~$ 锁文件等）。"""
    return name in _JUNK_FILES or name.startswith("~$")


def remove_dir_if_empty(dirpath: str) -> bool:
    """目录只含系统垃圾文件时，先删垃圾再删目录，返回是否删掉了目录。

    不递归；每次重新 `scandir`（自底向上遍历时 `os.walk` 的 `dirnames` 是
    进入子目录前的快照，用它判断会把“刚删空的父目录”误判为非空）。
    非空目录原样保留，含其中的垃圾文件。
    """
    scan_error: OSError | None = None
    entries: list[os.DirEntry[str]] = []
    try:
        entries = list(os.scandir(dirpath))
    except OSError as exc:
        scan_error = exc
    if scan_error is not None:
        # 目录不可读或已被并发删除：只记调试日志（调用方按“未删掉”处理），不打扰正式日志
        logger.debug("scan dir failed (%s): %s", dirpath, scan_error)
        return False
    junk_entries = []
    for entry in entries:
        try:
            junk = entry.is_file(follow_symlinks=False) and is_junk_file(entry.name)
        # entry.is_file() 失败说明不了这个条目是不是垃圾文件；这里保守当非垃圾，直接让 remove_dir_if_empty 返回 False。
        # 代价是目录及其中垃圾全部保留、需要人工确认后再清理，换取的是一律不误删身份不明的条目。
        except OSError:
            junk = False
        if not junk:
            return False
        junk_entries.append(entry)
    for entry in junk_entries:
        junk_error: OSError | None = None
        try:
            os.remove(entry.path)
        except OSError as exc:
            junk_error = exc
        if junk_error is not None:
            logger.debug("remove junk file failed (%s): %s", entry.name, junk_error)
            return False
    rmdir_error: OSError | None = None
    try:
        os.rmdir(dirpath)
    except OSError as exc:
        rmdir_error = exc
    if rmdir_error is not None:
        # 非空/被占用：保留目录并记录，不静默改变调用方语义
        logger.debug("rmdir failed (%s): %s", dirpath, rmdir_error)
        return False
    return True


def remove_empty_dirs(root: str) -> int:
    """自底向上删除所有空子目录，返回删除数量。不删除 root 本身。
    含系统垃圾文件（Thumbs.db/~$锁文件等）的目录也视为空目录处理。
    """
    # 长路径支持
    if os.name == "nt" and not root.startswith("\\\\?\\"):
        root = "\\\\?\\" + os.path.abspath(root)
    deleted = 0
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        if dirpath == root:
            continue
        if remove_dir_if_empty(dirpath):
            deleted += 1
    return deleted


def ensure_dir(path: str) -> str:
    """确保目录存在，返回规范化路径。"""
    os.makedirs(path, exist_ok=True)
    return os.path.abspath(path)


def make_standard_filename(
    logical_code: str,
    number: int,
    year: int,
    std_name: str = "",
    part: Optional[int] = None,
    ext: str = ".pdf",
    num_suffix: str = "",
    language: str = "",
    num_prefix: str = "",
    file_kind: str = "",
    raw_number: Optional[str] = None,
) -> str:
    """根据标准信息生成规范文件名：{代号} {编号}[.{部分号}]-{年份} {名称}[ 语言][ file_kind].<ext>

    编号段委托 `std_number_format.format_standard_number`（批次10 B-11）：修复 BPVC 下载件丢卷册
    （`ASME 8.1-2025.pdf` → `ASME BPVC.VIII.1-2025.pdf`），无年份（0）不再拼 `-0`。
    """
    win_code = safe_code_for_filename(logical_code)
    name_part = f" {safe_name_for_filename(re.sub(r'<[^>]+>', '', std_name))}" if std_name else ""
    lang_part = f"({language})" if language else ""
    # 修改单标识可能已包含在 std_name 里，避免重复追加成 "第1号修改单 第1号修改单"（2026-11-04）
    kind_part = f" {file_kind}" if file_kind and file_kind not in (std_name or "") else ""
    std_no = format_standard_number(
        win_code, number, part, year,
        num_prefix=num_prefix, num_suffix=num_suffix, raw_number=raw_number or "",
    )
    return f"{std_no}{name_part}{lang_part}{kind_part}{ensure_dot_ext(ext)}"


def ensure_dot_ext(ext: str) -> str:
    """确保文件扩展名以 '.' 开头。
    空字符串原样返回；已带点号不重复添加。
    """
    if not ext:
        return ext
    return ext if ext.startswith(".") else f".{ext}"


def move_to_unparseable(file_path: str, archive_root: str, error: Exception | None = None) -> str:
    """Q6-0: 将解析失败的文件移至 _unparseable/ 目录。
    同名文件自动追加时间戳后缀，不覆盖已有文件。
    """
    unparseable_dir = os.path.join(archive_root, "_unparseable")
    os.makedirs(unparseable_dir, exist_ok=True)

    basename = os.path.basename(file_path)
    dest = os.path.join(unparseable_dir, basename)

    if os.path.exists(dest):
        ts = datetime.now().strftime("%Y%m%d%H%M%S")
        name, ext = os.path.splitext(basename)
        dest = os.path.join(unparseable_dir, f"{name}_{ts}{ext}")

    shutil.move(file_path, dest)
    logger.warning(
        "解析失败，已移至 _unparseable/: %s -> %s, error=%s",
        file_path,
        dest,
        error,
    )
    return dest
