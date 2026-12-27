"""Serve the consolidated report and its local-only settings on loopback."""
from __future__ import annotations

import json
import sys
import errno
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


HOST = "127.0.0.1"
PORT = 8788
REPORT = Path(__file__).resolve().parent / "work/live_infron/report"
if __name__ == "__main__":
    # The desktop launcher runs Python in isolated mode.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from gateway_bench.local_settings import Settings, InvalidSettings, VaultError


class ReportHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, code, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        route = {"/_local/settings":"settings", "/_local/retest":"retest"}.get(self.path)
        if not route or not getattr(self.server, route, None):
            return self._json(404, {"error":"本机配置服务未启动。"})
        host = f"{HOST}:{self.server.server_port}"
        if (self.headers.get_all("Host") != [host] or self.headers.get_all("Origin") != ["http://"+host]
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or self.headers.get_all("X-JourneyBench") != [route]
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", []))!=1):
            return self._json(403, {"error":"请从本机报告打开设置。"})
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 16384:
                raise ValueError()
            self.connection.settimeout(10)
            body = json.loads(self.rfile.read(length).decode())
            if not isinstance(body,dict):
                raise ValueError()
        except (ValueError, RecursionError, OSError):
            return self._json(400, {"error":"请求格式无效。"})
        try:
            result = getattr(self.server,route).handle(body)
        except InvalidSettings as exc:
            return self._json(400, {"error":str(exc)})
        except VaultError:
            return self._json(409, {"error":"无法访问本机钥匙串。请检查权限或重新输入凭据。"})
        except Exception:
            # Never echo upstream errors, request bodies or secrets.
            return self._json(500, {"error":"本机配置操作未完成，请检查本机文件和权限。"})
        return self._json(200, result)

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):
        self.remaining = None
        port = self.server.server_port
        if self.headers.get("Host") not in {HOST, f"{HOST}:{port}"}:
            return self.send_error(400)
        raw = unquote(urlsplit(self.path).path)
        if "\x00" in raw or any(p.startswith(".") for p in raw.split("/")):
            return self.send_error(404)
        base = Path(self.directory).resolve()
        path = base / (raw.lstrip("/") or "index.html")
        if raw.startswith('/gw/local-runs/') and hasattr(self.server,'retest'):
            path = self.server.retest.media(raw)
        if path is None or path.resolve() != path or not path.is_file():
            return self.send_error(404)
        size = path.stat().st_size
        start, stop = 0, size
        value = self.headers.get("Range")
        if value:
            match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", value)
            lo, hi = match.groups() if match else ("", "")
            if lo:
                start = int(lo)
                if hi:
                    stop = min(size, int(hi) + 1)
            else:
                start = max(0, size - int(hi or 0))
            if start >= stop:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
        source = path.open("rb")
        source.seek(start)
        self.remaining = stop - start
        self.send_response(206 if value else 200)
        if value:
            self.send_header("Content-Range", f"bytes {start}-{stop-1}/{size}")
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Length", str(self.remaining))
        self.end_headers()
        return source

    def copyfile(self, source, outputfile):
        try:
            while self.remaining:
                data = source.read(min(self.remaining, 64 * 1024))
                if not data:
                    break
                outputfile.write(data)
                self.remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The browser may cancel a previous stream on seek.


def running(base: Path, port: int) -> bool:
    expected = (base / "index.html").read_bytes()
    conn = HTTPConnection(HOST, port, timeout=3)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        return response.status == 200 and response.read(len(expected) + 1) == expected
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def serve(base: Path = REPORT, port: int = PORT):
    manifest = "manifest.json"
    if base.is_symlink() or not (base / "index.html").is_file() or not (base / manifest).is_file():
        raise SystemExit(f"找不到可用的本地报告，请检查 {base}。")
    url = f"http://{HOST}:{port}/"
    try:
        server = ThreadingHTTPServer((HOST, port), partial(ReportHandler, directory=base))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        if running(base, port):
            print(f"本地报告正在运行，可直接打开 {url}")
            return
        raise SystemExit(f"端口 {port} 已被占用。已保留原进程。") from None
    if base.resolve()==REPORT.resolve():
        server.settings = Settings()
        from gateway_bench.retest_service import Retests
        server.retest = Retests()
    with server:
        print(f"请打开 {url}  查看报告。保留此窗口，按 Control+C 可停止服务。")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    serve()
