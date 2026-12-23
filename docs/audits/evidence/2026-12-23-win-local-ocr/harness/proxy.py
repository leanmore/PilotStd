"""Local MITM test proxy: serves a synthetic SAMR announcement + scanned PDF for Win exe OCR e2e."""

# 仅证据夹具：绑定 127.0.0.1，合成公告/扫描 PDF 来自同目录 harness；不发真实公告/不写生产。
# 目的：给真实 exe 的公告域路径一个可复现的“无文本层扫描 PDF”，对比旧/新 exe 的本地 OCR。
# 证书由临时 CA 签发，只通过隔离 config/.env 的 REQUESTS_CA_BUNDLE 信任；不入产品代码。
from __future__ import annotations

import json
import socket
import socketserver
import ssl
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

H = Path(r"C:\Temp\p5-win-ocr-harness")
LOG = H / "proxy.log"
_lock = threading.Lock()


def log(msg: str) -> None:
    """往夹具日志追加一行（仅在隔离测试目录；不记请求正文/密钥）。"""
    with _lock:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(datetime.now().isoformat(timespec="seconds") + " " + msg + "\n")


def response(body: bytes, ctype: str) -> bytes:
    """构造关闭连接的 HTTP/1.1 200 响应；夹具只服务已知小文件。"""
    return (
        b"HTTP/1.1 200 OK\r\nContent-Type: " + ctype.encode() + b"\r\nContent-Length: "
        + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body
    )


class Handler(socketserver.BaseRequestHandler):
    """本地 TLS CONNECT 代理：只响应合成公告列表/详情/扫描 PDF，其余 404。"""

    def _serve(self, sock, first: str) -> None:
        """按请求路径返回夹具内容（不访问真实 SAMR，不发任何真实文件）。"""
        try:
            parts = first.split()
            method = parts[0] if parts else ""
            target = parts[1] if len(parts) > 1 else "/"
            path = urlsplit(target).path
            log(f"{method} {target}")
            if "nocGBPage" in path:
                today = datetime.now().strftime("%Y-%m-%d")
                body = json.dumps({"rows": [{"PID": "P5-OCR-0001", "CODE": "2026年第1号", "TITLE": "测试扫描制度公告", "NOTICE_DATE": today, "STD_COUNT": "1"}], "total": 1}, ensure_ascii=False).encode()
                out = response(body, "application/json; charset=utf-8")
            elif "nocHBPage" in path or "nocDBPage" in path:
                out = response(b'{"rows":[],"total":0}', "application/json; charset=utf-8")
            elif "queryInfo" in path:
                html = ('<html><head><meta charset="utf-8"></head><body><p>测试扫描制度公告（本地夹具）</p>'
                        '<a href="https://std.sacinfo.org.cn/attachments/scan_announcement.pdf">附件：扫描制度 PDF</a>'
                        '</body></html>').encode()
                out = response(html, "text/html; charset=utf-8")
            elif "scan_announcement.pdf" in path:
                out = response((H / "scan_announcement.pdf").read_bytes(), "application/pdf")
            else:
                out = b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            sock.sendall(out)
        except Exception as exc:  # noqa: BLE001
            # 夹具代理异常只记日志并断开，不能影响被测 exe 的本地数据。
            log(f"ERR {type(exc).__name__}: {exc}")

    def handle(self) -> None:
        """处理 CONNECT 与内部 TLS 请求；逐连接结束，不支持长连接/大文件。"""
        sock = self.request
        sock.settimeout(30)
        buf = b""
        try:
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    return
                buf += chunk
            first = buf.split(b"\r\n", 1)[0].decode("utf-8", "replace")
            if first.startswith("CONNECT"):
                sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(str(H / "server.pem"), str(H / "server.key"))
                tls = ctx.wrap_socket(sock, server_side=True)
                tbuf = b""
                while b"\r\n\r\n" not in tbuf:
                    chunk = tls.recv(4096)
                    if not chunk:
                        return
                    tbuf += chunk
                tfirst = tbuf.split(b"\r\n", 1)[0].decode("utf-8", "replace")
                self._serve(tls, tfirst)
                try:
                    tls.close()
                except Exception:
                    pass
            else:
                self._serve(sock, first)
        except Exception as exc:  # noqa: BLE001
            # TLS 握手/连接失败（如客户端不信任夹具 CA）只记日志，不升级成真实网络。
            log(f"CONNERR {type(exc).__name__}: {exc}")


class Server(socketserver.ThreadingTCPServer):
    """测试用多线程 TCP 服务：仅绑定 127.0.0.1，可复用端口便于重跑。"""

    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with Server(("127.0.0.1", 8899), Handler) as srv:
        print("proxy listening 127.0.0.1:8899", flush=True)
        srv.serve_forever()
