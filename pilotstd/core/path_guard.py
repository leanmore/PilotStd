# 项目/核心/_脚本—路径遍历防护统一校验函数
import os

# 环境允许访问的额外目录（独立挂载点，与库根目录分离）
_DOCKER_EXTRA_ROOTS = ["/inbox", "/standards"]
# Windows 长路径前缀：`\\?\C:\...` 与 `\\?\UNC\srv\share\...`
_WIN_LONG_PREFIX = "\\\\?\\"
_WIN_UNC_PREFIX = "\\\\?\\UNC\\"


def normalize_path(path: str) -> str:
    """唯一的路径归一入口：去 Windows 长路径前缀后取 realpath。

    2026-12-13 V4-06：`os.path.realpath(r'\\\\?\\C:\\x')` 在 Windows 上原样保留前缀，
    与 `realpath(root)` 不可比，导致 `/api/archive` 把扫描器返回的合法路径判成越界。
    前缀剥离必须与平台无关（CI 在 Linux 上也要能跑红/绿测试），且兼容 UNC：
    `\\\\?\\UNC\\srv\\share` → `\\\\srv\\share`。真正的文件 I/O 仍走
    `file_utils.ensure_long_path`，这里只做比较/对外返回用的归一。
    """
    text = str(path)
    if text.upper().startswith(_WIN_UNC_PREFIX.upper()):
        text = "\\\\" + text[len(_WIN_UNC_PREFIX) :]
    elif text.startswith(_WIN_LONG_PREFIX):
        text = text[len(_WIN_LONG_PREFIX) :]
    return os.path.realpath(text)


def get_allowed_roots(config_root: str = "") -> list[str]:
    """返回允许访问的根目录列表。

    包含：用户配置的库根目录 + STANDARD_ROOT 环境变量 + Docker 固定挂载点。
    路径经 `normalize_path` 统一归一后去重。
    """
    roots: list[str] = []
    if config_root:
        roots.append(normalize_path(config_root))
    std_root = os.environ.get("STANDARD_ROOT", "")
    if std_root:
        std_real = normalize_path(std_root)
        if std_real not in roots:
            roots.append(std_real)
    for extra in _DOCKER_EXTRA_ROOTS:
        extra_real = normalize_path(extra)
        if extra_real not in roots:
            roots.append(extra_real)
    return roots


def validate_path_in_root(path: str, root: str) -> str:
    """校验 path 解析后的真实路径在 root 范围内，否则 raise ValueError。

    返回 path 的规范化绝对路径（已去 Windows 长路径前缀）。
    用于下载引擎、扫描器等需要确保写入路径不越界的场景。
    """
    real_path = normalize_path(path)
    real_root = normalize_path(root)
    if not real_path.startswith(real_root + os.sep) and real_path != real_root:
        raise ValueError(f"路径越界，拒绝写入: {path}")
    return real_path
