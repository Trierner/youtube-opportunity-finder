"""Local web interface for collecting channel data and analyzing it with Codex CLI."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from src.analyze_channel import OUTPUT_ROOT, PROJECT_ROOT, analyze_channel


STATIC = PROJECT_ROOT / "web"
DOWNLOADS = {"videos.csv", "videos.xlsx", "channel_analysis.json", "summary.txt", "prompt_analysis.txt", "codex_analysis.md"}
JOBS: dict[str, dict[str, Any]] = {}
LOCK = threading.Lock()
# ponytail: one worker queues heavy analyses; increase only if concurrent channels become necessary.
WORKERS = ThreadPoolExecutor(max_workers=1)


def channel_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        raise ValueError("Introduce una URL de canal de youtube.com.")
    if not parsed.path.startswith(("/@", "/channel/", "/c/", "/user/")):
        raise ValueError("La URL debe apuntar a un canal de YouTube.")
    return value.strip()


def run_dir(name: str) -> Path:
    if not name or Path(name).name != name:
        raise ValueError("Análisis no válido.")
    path = (OUTPUT_ROOT / name).resolve()
    if path.parent != OUTPUT_ROOT.resolve() or not (path / "channel_analysis.json").is_file():
        raise ValueError("Análisis no encontrado.")
    return path


def submit(kind: str, task: Callable[..., str], **kwargs) -> str:
    job_id = uuid.uuid4().hex
    with LOCK:
        JOBS[job_id] = {"status": "queued", "kind": kind, "phase": "queued", "detail": "Esperando al trabajo anterior."}

    def progress(phase: str, detail: str) -> None:
        with LOCK:
            JOBS[job_id].update(phase=phase, detail=detail)

    def work():
        started = time.monotonic()
        with LOCK:
            JOBS[job_id].update(status="running", started=started)
        try:
            result = task(progress=progress, **kwargs)
            with LOCK:
                JOBS[job_id].update(status="done", phase="done", detail="Proceso completado.", run=result, elapsed=int(time.monotonic() - started))
        except Exception as exc:
            with LOCK:
                JOBS[job_id].update(status="error", detail="El proceso se ha detenido.", message=str(exc), elapsed=int(time.monotonic() - started))

    WORKERS.submit(work)
    return job_id


def collect(url: str, limit: int | None, progress: Callable[[str, str], None] | None = None) -> str:
    path, _, _ = analyze_channel(url, limit=limit, on_status=progress)
    return path.name


def analyze_with_codex(name: str, progress: Callable[[str, str], None] | None = None) -> str:
    if progress:
        progress("prepare", "Leyendo los datos y preparando el prompt del canal.")
    path = run_dir(name)
    prompt = (path / "prompt_analysis.txt").read_text(encoding="utf-8")
    output = path / "codex_analysis.md"
    if progress:
        progress("generate", "Codex está redactando el informe. Esta fase puede tardar varios minutos.")
    try:
        result = subprocess.run(
            ["codex", "exec", "--ignore-user-config", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "-o", str(output), "-"],
            input=prompt,
            text=True,
            capture_output=True,
            cwd=path,
            timeout=600,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Codex CLI no está instalado o no está en PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Codex tardó más de 10 minutos. Puedes volver a intentarlo.") from exc
    if result.returncode or not output.is_file():
        if "model_not_found" in result.stderr:
            raise RuntimeError("El modelo de Codex no está disponible. Actualiza Codex CLI con `codex update` y vuelve a intentarlo.")
        lines = [line[:240] for line in (result.stderr or result.stdout).splitlines() if line.strip()]
        raise RuntimeError("Codex no pudo generar el informe. " + (lines[-1] if lines else "Comprueba `codex login status`."))
    if progress:
        progress("save", "Informe guardado y listo para consultar.")
    return name


class Handler(BaseHTTPRequestHandler):
    def send(self, code: int, data: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def json(self, code: int, value: object) -> None:
        self.send(code, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        parts = self.path.split("?")[0].strip("/").split("/")
        try:
            if self.path == "/" or self.path == "/index.html":
                return self.send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if parts == ["app.css"]:
                return self.send(200, (STATIC / "app.css").read_bytes(), "text/css; charset=utf-8")
            if parts == ["app.js"]:
                return self.send(200, (STATIC / "app.js").read_bytes(), "text/javascript; charset=utf-8")
            if parts == ["api", "runs"]:
                runs = [p.name for p in sorted((p for p in OUTPUT_ROOT.glob("*") if (p / "channel_analysis.json").is_file()), key=lambda p: p.stat().st_mtime, reverse=True)]
                return self.json(200, {"runs": runs})
            if len(parts) == 3 and parts[:2] == ["api", "jobs"]:
                with LOCK:
                    job = dict(JOBS[parts[2]]) if parts[2] in JOBS else None
                if job:
                    started = job.pop("started", None)
                    if started is not None and job["status"] == "running":
                        job["elapsed"] = int(time.monotonic() - started)
                return self.json(200 if job else 404, job or {"error": "Trabajo no encontrado."})
            if len(parts) == 3 and parts[:2] == ["api", "runs"]:
                path = run_dir(parts[2])
                payload = json.loads((path / "channel_analysis.json").read_text(encoding="utf-8"))
                payload["analysis"] = (path / "codex_analysis.md").read_text(encoding="utf-8") if (path / "codex_analysis.md").is_file() else None
                return self.json(200, payload)
            if len(parts) == 4 and parts[:2] == ["api", "files"] and parts[3] in DOWNLOADS:
                file = run_dir(parts[2]) / parts[3]
                if not file.is_file():
                    raise ValueError("Archivo no encontrado.")
                mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if file.suffix == ".xlsx" else "text/plain; charset=utf-8"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Disposition", f'attachment; filename="{file.name}"')
                self.send_header("Content-Length", str(file.stat().st_size))
                self.end_headers()
                self.wfile.write(file.read_bytes())
                return
            self.json(404, {"error": "Ruta no encontrada."})
        except ValueError as exc:
            self.json(404, {"error": str(exc)})

    def do_POST(self) -> None:
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 4096:
                raise ValueError("Solicitud demasiado grande.")
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/collect":
                url = channel_url(data.get("url", ""))
                limit = data.get("limit")
                if limit is not None and (type(limit) is not int or not 1 <= limit <= 500):
                    raise ValueError("El límite debe estar entre 1 y 500.")
                return self.json(202, {"job": submit("collect", collect, url=url, limit=limit)})
            if self.path == "/api/codex":
                name = data.get("run", "")
                run_dir(name)
                return self.json(202, {"job": submit("codex", analyze_with_codex, name=name)})
            self.json(404, {"error": "Ruta no encontrada."})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self.json(400, {"error": str(exc)})


def main() -> None:
    OUTPUT_ROOT.mkdir(exist_ok=True)
    server = ThreadingHTTPServer((os.environ.get("CANAL_HOST", "127.0.0.1"), 8765), Handler)
    print("Canal Estudio disponible en el puerto 8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        WORKERS.shutdown(wait=False)


if __name__ == "__main__":
    main()
