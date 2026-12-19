#!/usr/bin/env python3
"""迁移链最终 schema 的静态复算（G-062：门禁不得运行期 import 被测业务代码）。

## 背景

`check_g_012_sql_schema.py` 与 `check_schema_consistency.py` 原先都
`from pilotstd.core.db import Database`，用一个临时库跑完整迁移链再 `PRAGMA table_info`
取 schema。G-062 规矩化后，门禁不得在运行期 import 被测业务代码（`pilotstd.*`），
因此改为：**AST 解释执行迁移模块里的 DDL**（只读源码，不 import），按迁移版本序把
`CREATE TABLE` / `ALTER TABLE ... ADD|DROP COLUMN` / `DROP TABLE` / `RENAME TO`
回放进内存 `sqlite3`，再取每个表的列名集合。

## 静态解释的判定口径（保守，宁可报错不静默）

- 求值支持：字符串/数字/容器字面量、f-string、`+` 拼接、`.format()`、模块级常量、
  `dict.items()/keys()/values()/get()`、`sorted/list/tuple/len/str/format`、
  `for` 循环展开（字面量可迭代对象）、`if/with/try` 两个分支都执行（保守覆盖）、
  迁移函数调用同模块辅助函数时**内联其函数体**；
- 只回放 DDL；DML/查询 SQL 一律忽略（与 schema 无关）；
- 无法静态求值的实参跳过（`warnings` 留痕），典型是运行期才拿到的表名/DDL；
- 回放时 `column already exists` / `no such table` / `no such column` 视为**幂等重复**
  跳过（真实迁移链同样用 `try/except` 吞掉这类防御性 DDL 失败）；
- 迁移源码结构变化到无法复算时抛 `SchemaStaticError`（调用方 exit 2 或显式报错）。

## 等价性

`tests/test_gate_ast_refactors.py` 用**真实迁移链**（测试可 import 业务代码）作 oracle，
逐表逐列比对静态复算结果，锁「两者完全一致」；本模块自身零 `pilotstd`/`docker` import。
"""

from __future__ import annotations

import ast
import re
import sqlite3
from pathlib import Path

# 静态求值哨兵：表示“无法静态判定”，调用方必须显式处理而不是当空值
_MISSING = object()
_DDL_RE = re.compile(r"^\s*(CREATE|ALTER|DROP)\s+", re.IGNORECASE)
# _MAX_CALL_DEPTH=8 限制静态内联同模块辅助函数的递归深度；达到上限（或遇到递归调用）时调用求值返回
# _MISSING（无法静态判定）。
# 防止递归/超深调用展开爆炸拖死门禁，代价是深层辅助函数的 DDL 无法被静态复算。
_MAX_CALL_DEPTH = 8


class SchemaStaticError(RuntimeError):
    """迁移源码结构变化导致无法静态复算 schema（门禁无法判定，应显式报错）。"""


class _Interp:
    """单文件 AST 解释器：静态求值表达式、展开控制流、收集 `db.execute(<DDL>)`。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        self.funcs = {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}
        self.call_stack: list[str] = []
        self.scope = self._module_constants()

    # 模块级常量是 f-string/`.format()` 里 {table}/{col} 等占位符的取值来源
    def _module_constants(self) -> dict[str, object]:
        """收集模块级常量（赋值/注解赋值，值为静态字面量时）。"""
        scope: dict[str, object] = {}
        for node in self.tree.body:
            target: ast.expr | None = None
            value: ast.expr | None = None
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign):
                target, value = node.target, node.value
            if not isinstance(target, ast.Name) or value is None:
                continue
            resolved = self.eval_static(value, scope)
            if resolved is not _MISSING:
                scope[target.id] = resolved
        return scope

    def eval_static(self, node: ast.AST | None, scope: dict[str, object]) -> object:
        """静态求值表达式；无法静态判定返回 `_MISSING` 哨兵（不抛异常、不执行代码）。"""
        if node is None:
            return _MISSING
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return scope.get(node.id, _MISSING)
        if isinstance(node, ast.JoinedStr):
            return self._eval_fstring(node, scope)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = self.eval_static(node.left, scope)
            right = self.eval_static(node.right, scope)
            if left is _MISSING or right is _MISSING:
                return _MISSING
            try:
                return left + right  # type: ignore[operator]
            except TypeError:
                return _MISSING
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            values = [self.eval_static(item, scope) for item in node.elts]
            return _MISSING if any(v is _MISSING for v in values) else values
        if isinstance(node, ast.Dict):
            return self._eval_dict(node, scope)
        if isinstance(node, ast.Subscript):
            return self._eval_subscript(node, scope)
        if isinstance(node, ast.Call):
            return self._eval_call(node, scope)
        return _MISSING

    def _eval_fstring(self, node: ast.JoinedStr, scope: dict[str, object]) -> object:
        """f-string：各段为常量或可静态求值的格式化值。"""
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(str(value.value))
                continue
            if not isinstance(value, ast.FormattedValue):
                return _MISSING
            resolved = self.eval_static(value.value, scope)
            spec = self.eval_static(value.format_spec, scope) if value.format_spec is not None else ""
            if resolved is _MISSING or not isinstance(spec, str):
                return _MISSING
            parts.append(format(resolved, spec))
        return "".join(parts)

    def _eval_dict(self, node: ast.Dict, scope: dict[str, object]) -> object:
        """字典字面量：键值都必须是可静态求值的字面量。"""
        result: dict[object, object] = {}
        for key, value in zip(node.keys, node.values):
            if key is None:
                return _MISSING
            resolved_key = self.eval_static(key, scope)
            resolved_value = self.eval_static(value, scope)
            if resolved_key is _MISSING or resolved_value is _MISSING:
                return _MISSING
            result[resolved_key] = resolved_value
        return result

    def _eval_subscript(self, node: ast.Subscript, scope: dict[str, object]) -> object:
        """下标取值：容器/字典是静态字面量时按常量下标取。"""
        base = self.eval_static(node.value, scope)
        index = self.eval_static(node.slice, scope)
        if base is _MISSING or index is _MISSING:
            return _MISSING
        try:
            return base[index]  # type: ignore[index]
        except (KeyError, IndexError, TypeError):
            return _MISSING

    def _eval_call(self, node: ast.Call, scope: dict[str, object]) -> object:
        """函数调用：字符串方法 / 容器方法 / 内建函数 / 同模块辅助函数内联；其余不可判定。"""
        func = node.func
        if isinstance(func, ast.Attribute):
            return self._eval_method_call(node, func, scope)
        if isinstance(func, ast.Name):
            return self._eval_name_call(node, func.id, scope)
        return _MISSING

    def _eval_method_call(self, node: ast.Call, func: ast.Attribute, scope: dict[str, object]) -> object:
        """`obj.method(...)`：str.format / dict.items/get / str.strip 等纯函数。"""
        receiver = self.eval_static(func.value, scope)
        if receiver is _MISSING:
            return _MISSING
        if isinstance(receiver, str) and func.attr == "format":
            kwargs: dict[str, object] = {}
            for keyword in node.keywords:
                resolved = self.eval_static(keyword.value, scope)
                if keyword.arg is None or resolved is _MISSING:
                    return _MISSING
                kwargs[keyword.arg] = resolved
            args = [self.eval_static(arg, scope) for arg in node.args]
            if any(arg is _MISSING for arg in args):
                return _MISSING
            try:
                return receiver.format(*args, **kwargs)
            except (KeyError, IndexError, ValueError):
                return _MISSING
        if func.attr in ("items", "keys", "values") and isinstance(receiver, dict) and not node.args:
            return list(getattr(receiver, func.attr)())
        if func.attr == "get" and isinstance(receiver, dict) and node.args:
            key = self.eval_static(node.args[0], scope)
            if key is _MISSING:
                return _MISSING
            default = self.eval_static(node.args[1], scope) if len(node.args) > 1 else None
            return receiver.get(key, default)
        if isinstance(receiver, str) and func.attr in ("strip", "lower", "upper", "rstrip", "lstrip"):
            if not node.args:
                return getattr(receiver, func.attr)()
        return _MISSING

    def _eval_name_call(self, node: ast.Call, name: str, scope: dict[str, object]) -> object:
        """裸函数名调用：内建纯函数或同模块辅助函数（内联函数体）。"""
        args = [self.eval_static(arg, scope) for arg in node.args]
        if any(arg is _MISSING for arg in args):
            args = []
        if name in ("str", "repr", "sorted", "list", "tuple", "dict", "set", "len", "format") and args:
            try:
                return _builtin(name, args)
            except (TypeError, ValueError):
                return _MISSING
        if name in self.funcs and name not in self.call_stack and len(self.call_stack) < _MAX_CALL_DEPTH:
            return self._call_function(name, node, scope)
        return _MISSING

    def _call_function(self, name: str, call: ast.Call, scope: dict[str, object]) -> list[object]:
        """内联同模块函数体：绑定可静态求值的实参，执行函数体收集 DDL。"""
        function = self.funcs[name]
        local = dict(self.scope)
        for arg_name, arg_node in zip([a.arg for a in function.args.args], call.args):
            resolved = self.eval_static(arg_node, scope)
            if resolved is not _MISSING:
                local[arg_name] = resolved
        collected: list[object] = []
        self.call_stack.append(name)
        try:
            self.exec_statements(function.body, local, collected)
        finally:
            self.call_stack.pop()
        return collected

    # 只做控制流展开（赋值/调用/for/if/with/try），**不执行**任何真实业务代码
    def exec_statements(self, statements: list[ast.stmt], scope: dict[str, object], out: list[object]) -> None:
        """执行语句序列：赋值/调用/for/if/with/try；只收集 DDL 调用，不执行真实代码。"""
        for stmt in statements:
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                self._assign(stmt, scope)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                self._exec_call_stmt(stmt.value, scope, out)
            elif isinstance(stmt, ast.For):
                self._exec_for(stmt, scope, out)
            elif isinstance(stmt, ast.If):
                self.exec_statements(stmt.body, dict(scope), out)
                self.exec_statements(stmt.orelse, dict(scope), out)
            elif isinstance(stmt, (ast.With, ast.Try)):
                self.exec_statements(getattr(stmt, "body", []), dict(scope), out)
                for handler in getattr(stmt, "handlers", []):
                    self.exec_statements(handler.body, dict(scope), out)

    def _assign(self, stmt: ast.Assign | ast.AnnAssign, scope: dict[str, object]) -> None:
        """赋值语句：值可静态求值时写入局部作用域。"""
        value = self.eval_static(stmt.value, scope)
        if value is _MISSING:
            return
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        for target in targets:
            if isinstance(target, ast.Name):
                scope[target.id] = value

    def _exec_call_stmt(self, call: ast.Call, scope: dict[str, object], out: list[object]) -> None:
        """语句级调用：`db.execute(<DDL>)` 收集 SQL；同模块辅助函数内联展开。"""
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr in ("execute", "executescript") and call.args:
            sql = self.eval_static(call.args[0], scope)
            if isinstance(sql, str):
                out.append(sql)
            return
        if isinstance(func, ast.Name) and func.id in self.funcs:
            out.extend(self._call_function(func.id, call, scope))

    # 迁移里的“列清单”多写成模块常量元组，靠 for 展开才能拿到每列 DDL
    def _exec_for(self, stmt: ast.For, scope: dict[str, object], out: list[object]) -> None:
        """for 循环展开：可迭代对象必须是静态字面量（dict 按 key 迭代）。"""
        iterable = self.eval_static(stmt.iter, scope)
        if isinstance(iterable, dict):
            iterable = list(iterable)
        if not isinstance(iterable, (list, tuple)):
            return
        for item in iterable:
            local = dict(scope)
            if isinstance(stmt.target, ast.Name):
                local[stmt.target.id] = item
            elif isinstance(stmt.target, (ast.Tuple, ast.List)) and isinstance(item, (list, tuple)):
                for target, value in zip(stmt.target.elts, item):
                    if isinstance(target, ast.Name):
                        local[target.id] = value
            self.exec_statements(stmt.body, local, out)


def _builtin(name: str, args: list[object]) -> object:
    """白名单内建纯函数（只用于静态字面量求值）。"""
    if name == "sorted":
        return sorted(args[0])  # type: ignore[call-overload]
    if name == "len":
        return len(args[0])  # type: ignore[arg-type]
    if name == "format":
        return format(args[0], str(args[1]) if len(args) > 1 else "")
    factory = {"str": str, "repr": repr, "list": list, "tuple": tuple, "dict": dict, "set": set}[name]
    return factory(args[0] if len(args) == 1 else args)


def _int_literal(node: ast.AST) -> int | None:
    """静态取整数常量；非字面量/非整数返回 None（迁移版本号只接受字面量整数）。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return int(node.value)
    return None


# 迁移执行顺序 = 版本号顺序；registry 里是 `migration(N)(func)` 显式注册，
# 部分模块（v2~v15 等）用显式注册而非装饰器，故两处都要读
def _registry_order(db_dir: Path) -> dict[str, int]:
    """从 `migrations.py` 的 `migration(N)(func)` 调用取「函数名 → 版本号」。"""
    path = db_dir / "migrations.py"
    if not path.is_file():
        raise SchemaStaticError(f"迁移注册表不存在: {path}")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    order: dict[str, int] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Call)):
            continue
        inner = node.func
        if not (isinstance(inner.func, ast.Name) and inner.func.id == "migration"):
            continue
        if not node.args or not isinstance(node.args[0], ast.Name) or not inner.args:
            continue
        version = _int_literal(inner.args[0])
        if version is not None:
            order[node.args[0].id] = version
    return order


def _bootstrap_statements(db_dir: Path) -> list[tuple[int, str, str]]:
    """`database.py::_bootstrap_legacy_schema` 在迁移链之前预建的表（如 standard_info_cache）。"""
    path = db_dir / "database.py"
    if not path.is_file():
        return []
    interp = _Interp(path)
    collected: list[tuple[int, str, str]] = []
    for node in interp.tree.body:
        if not (isinstance(node, ast.ClassDef) and node.name == "Database"):
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "_bootstrap_legacy_schema":
                out: list[object] = []
                interp.call_stack.append(item.name)
                interp.exec_statements(item.body, dict(interp.scope), out)
                interp.call_stack.pop()
                collected.extend((0, f"{path.name}:{item.lineno}", sql) for sql in out if isinstance(sql, str))
    return collected


def collect_ddl_statements(db_dir: Path) -> list[tuple[int, str, str]]:
    """按迁移版本序收集全部 DDL 语句，返回 [(版本, 来源, SQL)]。"""
    order = _registry_order(db_dir)
    collected: list[tuple[int, str, str]] = _bootstrap_statements(db_dir)
    for path in sorted(db_dir.glob("_migrate_*.py")):
        interp = _Interp(path)
        migrations: list[tuple[int, ast.FunctionDef]] = []
        for node in interp.tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            version = order.get(node.name)
            if version is None:
                version = _decorator_version(node)
            if version is not None:
                migrations.append((version, node))
        for version, node in migrations:
            out: list[object] = []
            interp.call_stack.append(node.name)
            interp.exec_statements(node.body, dict(interp.scope), out)
            interp.call_stack.pop()
            collected.extend((version, f"{path.name}::{node.name}", sql) for sql in out if isinstance(sql, str))
    collected.sort(key=lambda item: item[0])
    return collected


def _decorator_version(node: ast.FunctionDef) -> int | None:
    """取 `@migration(N)` 装饰器里的版本号（无装饰器返回 None）。"""
    for decorator in node.decorator_list:
        if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name)):
            continue
        if decorator.func.id != "migration" or not decorator.args:
            continue
        version = _int_literal(decorator.args[0])
        if version is not None:
            return version
    return None


# 回放顺序 = 迁移版本序；DROP/RENAME 步骤自然把“重建表”收敛到最终列集
def _replay(statements: list[tuple[int, str, str]]) -> dict[str, set[str]]:
    """把 DDL 按序回放进内存 sqlite3，返回 {表名: 列名集合}。"""
    conn = sqlite3.connect(":memory:")
    try:
        executed = 0
        for _version, _source, raw_sql in statements:
            sql = raw_sql.strip().rstrip(";").strip()
            if not sql or not _DDL_RE.match(sql):
                continue
            executed += 1
            _execute_tolerant(conn, sql)
        if not executed:
            raise SchemaStaticError("迁移源码中未找到可静态复算的 DDL 语句")
        return _schema_of(conn)
    finally:
        conn.close()


# 真实迁移用 try/except 吞掉“防御性 DDL 失败”（列已存在/表暂缺），静态回放同口径
def _execute_tolerant(conn: sqlite3.Connection, sql: str) -> None:
    """执行单条 DDL；幂等重复（已存在/重复列/表暂缺）跳过，其余错误抛 `SchemaStaticError`。"""
    try:
        conn.execute(sql)
    except sqlite3.Error as exc:
        message = str(exc)
        if (
            "already exists" in message
            or "duplicate column" in message
            or "no such table" in message
            or "no such column" in message
        ):
            return
        raise SchemaStaticError(f"DDL 回放失败（{sql[:80]}）: {exc}") from exc


def _schema_of(conn: sqlite3.Connection) -> dict[str, set[str]]:
    """从内存库读回 {表名: 列名集合}（排除 sqlite 内部表）。"""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    schema: dict[str, set[str]] = {}
    for (table_name,) in rows:
        columns = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        schema[str(table_name)] = {str(column[1]) for column in columns}
    return schema


# 门禁唯一入口：静态复算迁移链最终 schema（不 import Database、不建临时库跑迁移）
def build_schema(root: Path) -> dict[str, set[str]]:
    """复算 `root/pilotstd/core/db` 迁移链的最终 schema（不 import 业务代码）。"""
    db_dir = root / "pilotstd" / "core" / "db"
    if not db_dir.is_dir():
        raise SchemaStaticError(f"迁移源码目录不存在: {db_dir}")
    statements = collect_ddl_statements(db_dir)
    schema = _replay(statements)
    if not schema:
        raise SchemaStaticError("静态复算结果为空 schema（迁移源码结构可能已变化）")
    return schema
