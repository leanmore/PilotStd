# tests/test_dpapi_key.py
"""DPAPI 凭据保护：Windows 分支加解密 + 旧明文自动升级 + Linux/CI 行为不变。

测试策略（权限评估 §五 / 对齐白皮书 §五）：
- Windows 上做真实 DPAPI roundtrip（当前用户凭据）；
- 非 Windows 或模拟"DPAPI 不可用"时验证明文回退分支；
- 用 monkeypatch 控制 `dpapi.is_supported()`，两种平台分支都被覆盖（不依赖 CI 平台）。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from pilotstd.core.config import crypto, dpapi

IS_WINDOWS = sys.platform == "win32"
requires_windows = pytest.mark.skipif(not IS_WINDOWS, reason="DPAPI 仅 Windows 可用")


@pytest.fixture(autouse=True)
def _reset_paths():
    """crypto 生成新 key 时会查 DB（paths 端口），用例间保持默认语义。"""
    from pilotstd.core.config import host_paths

    host_paths.reset()
    yield
    host_paths.reset()


class TestDpapiPrimitives:
    """dpapi 模块自身。"""

    def test_magic_prefix_detection(self):
        assert dpapi.is_encrypted(dpapi.MAGIC + b"x") is True
        assert dpapi.is_encrypted(b"plain-fernet-key") is False

    @requires_windows
    def test_roundtrip_windows(self):
        secret = b"0123456789abcdef0123456789abcdef"
        blob = dpapi.protect(secret)
        assert dpapi.is_encrypted(blob)
        assert blob != secret
        assert dpapi.unprotect(blob) == secret

    @requires_windows
    def test_tampered_blob_raises(self):
        blob = dpapi.MAGIC + b"not-a-real-dpapi-blob"
        with pytest.raises(dpapi.DPAPIError):
            dpapi.unprotect(blob)

    @requires_windows
    def test_ctypes_fallback_roundtrip(self):
        """win32crypt 不可用时的 ctypes 直调分支（优先/回退两条路径都要能解）。"""
        secret = b"ctypes-fallback-secret"
        blob = dpapi._protect_ctypes(secret)
        assert dpapi._unprotect_ctypes(blob) == secret

    def test_protect_rejected_on_non_windows(self, monkeypatch):
        monkeypatch.setattr(dpapi, "is_supported", lambda: False)
        with pytest.raises(dpapi.DPAPIError):
            dpapi.protect(b"secret")
        with pytest.raises(dpapi.DPAPIError):
            dpapi.unprotect(dpapi.MAGIC + b"x")


class TestFernetKeyStorage:
    """`_get_fernet` 的存储分支：新 key 生成 / DPAPI 读写 / 旧明文升级。"""

    def _key_file(self, tmp_path: Path) -> Path:
        return tmp_path / ".fernet_key"

    @requires_windows
    def test_new_key_stored_as_dpapi_ciphertext(self, tmp_path):
        crypto._get_fernet(str(tmp_path))
        raw = self._key_file(tmp_path).read_bytes()
        assert dpapi.is_encrypted(raw)
        # 能解出合法 Fernet key（44 字节 urlsafe base64）
        key = dpapi.unprotect(raw)
        assert Fernet(key).encrypt(b"x")

    @requires_windows
    def test_ciphertext_key_reloads(self, tmp_path):
        first = crypto._get_fernet(str(tmp_path))
        token = first.encrypt(b"payload")
        second = crypto._get_fernet(str(tmp_path))
        assert second.decrypt(token) == b"payload"

    @requires_windows
    def test_legacy_plaintext_upgraded_with_bak(self, tmp_path):
        legacy_key = Fernet.generate_key()
        key_file = self._key_file(tmp_path)
        key_file.write_bytes(legacy_key)

        fernet = crypto._get_fernet(str(tmp_path))
        token = fernet.encrypt(b"payload")
        assert fernet.decrypt(token) == b"payload"

        # 升级：文件变密文，旧明文留在 .bak 供回滚
        assert dpapi.is_encrypted(key_file.read_bytes())
        assert (tmp_path / ".fernet_key.bak").read_bytes() == legacy_key
        # 升级后可继续解密旧密文
        assert crypto._get_fernet(str(tmp_path)).decrypt(token) == b"payload"

    @requires_windows
    def test_key_write_is_atomic_no_temp_residue(self, tmp_path):
        """密钥写入用临时文件 + os.replace（并发读者不会读到半截 DPAPI 密文）。"""
        crypto._get_fernet(str(tmp_path))
        residues = [p.name for p in tmp_path.glob(".fernet_key.*")]
        assert residues == []
        assert self._key_file(tmp_path).exists()

    @requires_windows
    def test_ciphertext_trailing_whitespace_is_not_stripped(self, tmp_path, monkeypatch):
        """DPAPI 密文末字节可能是空白字符：读取不得 strip（否则密文被截断、报数据无效）。"""
        key = Fernet.generate_key()
        fake_blob = dpapi.MAGIC + b"ciphertext-tail-with-space "
        (tmp_path / ".fernet_key").write_bytes(fake_blob)

        def _unprotect(payload: bytes) -> bytes:
            assert payload == fake_blob, "ciphertext was stripped before DPAPI decrypt"
            return key

        monkeypatch.setattr(dpapi, "unprotect", _unprotect)
        fernet = crypto._get_fernet(str(tmp_path))
        token = fernet.encrypt(b"payload")
        assert fernet.decrypt(token) == b"payload"

    def test_non_windows_keeps_plaintext(self, tmp_path, monkeypatch):
        monkeypatch.setattr(dpapi, "is_supported", lambda: False)
        crypto._get_fernet(str(tmp_path))
        raw = self._key_file(tmp_path).read_bytes()
        assert not dpapi.is_encrypted(raw)
        assert Fernet(raw).encrypt(b"x")

    def test_dpapi_decrypt_failure_is_explicit(self, tmp_path, monkeypatch):
        key_file = self._key_file(tmp_path)
        key_file.write_bytes(dpapi.MAGIC + b"corrupted")

        def _boom(_payload: bytes) -> bytes:
            raise dpapi.DPAPIError("wrong user")

        monkeypatch.setattr(dpapi, "unprotect", _boom)
        with pytest.raises(RuntimeError, match="DPAPI"):
            crypto._get_fernet(str(tmp_path))
        # 失败时不得静默重建/清空密钥文件
        assert key_file.read_bytes() == dpapi.MAGIC + b"corrupted"


def test_win_error_helper_returns_oserror():
    """`_win_error()` 在 Windows/Linux 都必须返回 OSError（CI mypy attr-defined 修复的回归）。"""
    from pilotstd.core.config.dpapi import _win_error

    err = _win_error()
    assert isinstance(err, OSError)
