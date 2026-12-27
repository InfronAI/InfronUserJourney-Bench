"""Local read-only HTTP server for browsing the Infron.ai Live Evaluation & UX Analytics Web UI."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .report import export_live_report


class QuietStaticHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".csv": "text/csv; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".jpg": "image/jpeg",
    }

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format, *args):
        pass


def serve_webui(db, out_dir, *, host="127.0.0.1", port=8788):
    out_path = Path(out_dir).resolve()
    export_live_report(db, out_path)
    serve_report(out_path,host=host,port=port)


def serve_report(out_dir, *, host="127.0.0.1", port=8788):
    """Serve the last curated export without opening or upgrading the live database."""
    out_path=Path(out_dir).resolve()
    if not (out_path/"index.html").is_file():
        raise FileNotFoundError("找不到导出的报告首页")
    handler = partial(QuietStaticHandler, directory=str(out_path))
    with ThreadingHTTPServer((host, port), handler) as httpd:
        actual_port = httpd.server_address[1]
        print(f"Web UI 已启动: http://{host}:{actual_port}/", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
