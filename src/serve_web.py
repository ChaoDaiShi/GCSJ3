"""Serve the local Vue dashboard and its SQLite-backed analysis API."""

from __future__ import annotations

import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from rs_urban.accuracy_review import review_accuracy
from rs_urban.web_analysis import driver_analysis, expansion_analysis, open_snapshot, options, township_associations


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = "/api/v1/analysis/"


class DashboardServer(ThreadingHTTPServer):
    # 多个页面同时请求脚本、字体和栅格时，Windows 默认的 5 个待接连接会溢出。
    request_queue_size = 128


def probe_pixel(path, column, row):
    """Read one registered pair, using unscaled display-independent data."""
    if not path.is_file():
        raise ValueError("该批次没有可供取样的地表反射率。")
    values = np.load(path, mmap_mode="r", allow_pickle=False)
    height, width = values.shape[:2]
    if (type(row) is not int or type(column) is not int or
            not (0 <= row < height and 0 <= column < width)):
        raise ValueError("请选择影像窗口内的整数像元位置。")
    pair = []
    for sample in values[row, column]:
        if not np.isfinite(sample).all():
            pair.append(None)
            continue
        red, nir = float(sample[2]), float(sample[3])
        ndvi = (nir - red) / (nir + red) if nir + red > 0 else None
        pair.append({"bands": sample.tolist(), "ndvi": ndvi})
    return {"column": column, "row": row, "pair": pair}


def handler(public_api, database, frontend):
    class DashboardHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=frontend, **kwargs)

        def end_headers(self):
            # 批次号沿用时，JSON 内容仍可更新。入口页和同名图件在重用前也须向服务核对。
            path = urlsplit(self.path).path
            if path.startswith(ANALYSIS) or (path.startswith("/api/v1/") and path.endswith(".json")):
                self.send_header("Cache-Control", "no-store")
            elif path.startswith("/api/v1/") or not Path(path).suffix or path.endswith(".html"):
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def analysis(self, run_id, query, version=1):
            manifest_path = public_api / "manifest.json"
            if not manifest_path.is_file():
                self.reply(404, {"error": "当前没有已发布的分析批次。"})
                return
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not run_id or run_id != manifest["run_id"]:
                self.reply(409, {"error": "发布批次已更新，请刷新页面后重试。"})
                return
            if manifest.get("analysis_version", 0) < version:
                self.reply(409, {"error": "当前批次需要重新发布才能执行此分析。"})
                return
            if not (database / f"{run_id}.sqlite").is_file():
                self.reply(404, {"error": "当前批次缺少分析数据库，请重新发布成果。"})
                return
            try:
                with open_snapshot(database, run_id) as db:
                    data = query(db)
            except (ValueError, TypeError) as exc:
                self.reply(400, {"error": str(exc)})
                return
            self.reply(200, {"run_id": run_id, "data": data})

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == f"{ANALYSIS}options":
                self.analysis(parse_qs(url.query).get("run_id", [""])[0], options)
                return
            super().do_GET()

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in (f"{ANALYSIS}drivers", f"{ANALYSIS}expansion", f"{ANALYSIS}associations",
                            f"{ANALYSIS}accuracy", f"{ANALYSIS}probe"):
                self.reply(404, {"error": "分析接口不存在。"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 32_768:
                    raise ValueError()
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError()
            except (ValueError, UnicodeError):
                self.reply(400, {"error": "请求需要有效的 JSON 分析参数。"})
                return
            run_id = payload.get("run_id")
            if path.endswith("/probe"):
                self.analysis(run_id, lambda _: probe_pixel(
                    database / f"{run_id}.npy", payload.get("column"), payload.get("row"),
                ), version=2)
                return
            if path.endswith("/accuracy"):
                self.analysis(run_id, lambda db: review_accuracy(db, payload.get("classes")), version=2)
                return
            if path.endswith("/associations"):
                def query(db):
                    method = payload.get("method")
                    if not isinstance(method, str):
                        raise ValueError("请选择分析方案。")
                    return township_associations(
                        db, method, payload.get("metric"), payload.get("units"), payload.get("factors"),
                    )
            elif path.endswith("/drivers"):
                def query(db):
                    method = payload.get("method")
                    if not isinstance(method, str):
                        raise ValueError("请选择分析方案。")
                    return driver_analysis(db, method, payload.get("factors"), payload.get("scatter_factor"))
            else:
                def query(db):
                    return expansion_analysis(db, payload.get("metric"), payload.get("units"))
            self.analysis(run_id, query)

        def translate_path(self, path):
            url = urlsplit(path).path
            if url.startswith("/api/v1/"):
                if url == "/api/v1/manifest.json":
                    return str(public_api / "manifest.json")
                # Reuse the standard server path normalization for published assets.
                normalized = Path(super().translate_path("/" + url.removeprefix("/api/v1/")))
                return str(public_api / normalized.relative_to(frontend))
            candidate = Path(super().translate_path(path))
            if not candidate.is_file() and not Path(url).suffix:
                return str(frontend / "index.html")
            return str(candidate)

    return DashboardHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--api-root", type=Path, default=ROOT / "outputs/atlas/unified/api/v1")
    parser.add_argument("--database", type=Path, default=ROOT / "outputs/atlas/unified/database")
    parser.add_argument("--frontend", type=Path, default=ROOT / "outputs/atlas/site")
    args = parser.parse_args()
    server = DashboardServer(("127.0.0.1", args.port), handler(
        args.api_root.resolve(), args.database.resolve(), args.frontend.resolve(),
    ))
    print(f"Dashboard: http://127.0.0.1:{args.port}/", flush=True)
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
