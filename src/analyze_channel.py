from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / "output"
YOUTUBE_BASE_URL = "https://www.youtube.com"
CHANNEL_TAB_SUFFIXES = ("/videos", "/shorts", "/streams")
YOUTUBE_VIDEO_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze a YouTube channel and export video performance files."
    )
    parser.add_argument("channel_url", help="YouTube channel URL to analyze")
    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_ROOT),
        help="Directory where analysis folders will be created",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of videos to analyze",
    )
    return parser.parse_args()


def fetch_channel(
    channel_url: str,
    limit: int | None = None,
    on_status: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    try:
        from yt_dlp import YoutubeDL
    except ModuleNotFoundError as exc:
        raise RuntimeError("Missing dependency: install yt-dlp with pip.") from exc

    ydl_opts: dict[str, Any] = {
        "extract_flat": False,
        "ignoreerrors": True,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }

    if limit:
        ydl_opts["playlistend"] = limit

    with YoutubeDL(ydl_opts) as ydl:
        if on_status:
            on_status("fetch", "Leyendo el canal y los metadatos de sus vídeos. En canales grandes puede tardar varios minutos.")
        info = ydl.extract_info(channel_url, download=False)

        if info:
            info = expand_channel_tabs(info, ydl, channel_url, limit, on_status)

    if not info:
        raise RuntimeError("yt-dlp did not return channel data.")

    return info


def expand_channel_tabs(
    info: dict[str, Any],
    ydl: Any,
    channel_url: str,
    limit: int | None = None,
    on_status: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    entries = collect_entries(info)

    if any(is_video_entry(entry) for entry in entries):
        return info

    tab_urls = channel_tab_urls(entries) or fallback_channel_tab_urls(channel_url)
    if not tab_urls:
        return info

    expanded_entries: list[dict[str, Any]] = []
    for tab_url in tab_urls:
        if on_status:
            on_status("fetch", f"Leyendo la pestaña {tab_url.rsplit('/', 1)[-1]} del canal.")
        tab_info = ydl.extract_info(tab_url, download=False)
        expanded_entries.extend(collect_entries(tab_info or {}))

        if limit and len([entry for entry in expanded_entries if is_video_entry(entry)]) >= limit:
            break

    video_entries = [entry for entry in expanded_entries if is_video_entry(entry)]
    if not video_entries:
        return info

    expanded_info = dict(info)
    expanded_info["entries"] = video_entries[:limit] if limit else video_entries
    return expanded_info


def collect_entries(info: dict[str, Any]) -> list[dict[str, Any]]:
    raw_entries = info.get("entries") or []
    entries = [entry for entry in raw_entries if entry]

    if not entries and info.get("id"):
        entries = [info]

    return entries


def is_video_entry(entry: dict[str, Any]) -> bool:
    candidate_values = [
        entry.get("webpage_url"),
        entry.get("url"),
        entry.get("original_url"),
    ]

    for value in candidate_values:
        if is_video_url(value) or is_video_id(value):
            return True

    return is_video_id(entry.get("id"))


def is_video_url(value: Any) -> bool:
    if not value:
        return False

    text = str(value)
    return (
        "youtube.com/watch" in text
        or "/watch?" in text
        or "youtu.be/" in text
        or "youtube.com/shorts/" in text
        or "/shorts/" in text
    )


def is_video_id(value: Any) -> bool:
    return bool(value and YOUTUBE_VIDEO_ID_RE.fullmatch(str(value)))


def channel_tab_urls(entries: list[dict[str, Any]]) -> list[str]:
    urls: list[str] = []

    for entry in entries:
        url = normalize_youtube_url(entry.get("webpage_url") or entry.get("url"))
        if url and is_channel_tab_url(url) and url not in urls:
            urls.append(url)

    return urls


def normalize_youtube_url(value: Any) -> str | None:
    if not value:
        return None

    text = str(value)
    if text.startswith("/"):
        return f"{YOUTUBE_BASE_URL}{text}"
    if text.startswith("http://") or text.startswith("https://"):
        return text

    return None


def is_channel_tab_url(url: str) -> bool:
    clean_url = url.rstrip("/")
    return any(clean_url.endswith(suffix) for suffix in CHANNEL_TAB_SUFFIXES)


def fallback_channel_tab_urls(channel_url: str) -> list[str]:
    clean_url = channel_url.rstrip("/")
    if is_channel_tab_url(clean_url):
        return [clean_url]

    return [f"{clean_url}{suffix}" for suffix in CHANNEL_TAB_SUFFIXES[:2]]


def normalize_video(entry: dict[str, Any]) -> dict[str, Any]:
    upload_date = format_upload_date(entry.get("upload_date") or entry.get("release_date"))
    duration_seconds = entry.get("duration")
    view_count = parse_int(entry.get("view_count"))

    return {
        "title": entry.get("title") or "Untitled",
        "url": video_url(entry),
        "date": upload_date,
        "views": view_count,
        "duration": format_duration(duration_seconds),
        "duration_seconds": int(duration_seconds) if isinstance(duration_seconds, int) else None,
        "description": clean_description(entry.get("description")),
        "tags": ", ".join(entry.get("tags") or []),
    }


def video_url(entry: dict[str, Any]) -> str:
    if entry.get("webpage_url"):
        return str(entry["webpage_url"])

    if is_video_url(entry.get("url")):
        return normalize_youtube_url(entry["url"]) or str(entry["url"])

    video_id = entry.get("id")
    if is_video_id(video_id):
        return f"https://www.youtube.com/watch?v={video_id}"

    if is_video_id(entry.get("url")):
        return f"https://www.youtube.com/watch?v={entry['url']}"

    return ""


def parse_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = re.sub(r"[^\d]", "", value)
        return int(digits) if digits else None

    return None


def clean_description(value: Any, max_length: int = 500) -> str | None:
    if not value:
        return None

    text = re.sub(r"\s+", " ", str(value)).strip()
    return text[:max_length]


def format_upload_date(value: Any) -> str | None:
    if not value:
        return None

    text = str(value)
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"

    return text


def format_duration(seconds: Any) -> str | None:
    if not isinstance(seconds, int):
        return None

    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"

    return f"{minutes}:{secs:02d}"


def build_stats(videos: list[dict[str, Any]], as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or datetime.now(timezone.utc).date()
    for video in videos:
        duration = video.get("duration_seconds")
        video["format"] = (
            "Shorts" if "/shorts/" in str(video.get("url") or "")
            else "Breve (≤3 min)" if isinstance(duration, int) and 0 < duration <= 180
            else "Largo (>3 min)" if isinstance(duration, int) and duration > 180
            else "Sin duración"
        )
        try:
            age = (as_of - date.fromisoformat(video["date"])).days
        except (TypeError, ValueError, KeyError):
            age = -1
        video["age_days"] = age if age >= 0 else None
        video["age_group"] = (
            "0–30 días" if 0 <= age <= 30 else
            "31–90 días" if age <= 90 and age >= 0 else
            "Más de 90 días" if age > 90 else "Sin fecha"
        )

    view_values = [video["views"] for video in videos if isinstance(video.get("views"), int)]
    median_views = median(view_values) if view_values else 0
    sorted_by_views = sorted(
        [video for video in videos if isinstance(video.get("views"), int)],
        key=lambda video: video["views"],
        reverse=True,
    )

    top_videos = sorted_by_views[:10]
    highlighted = [
        video
        for video in sorted_by_views
        if median_views and video["views"] >= median_views * 3
    ]
    weak = [
        video
        for video in reversed(sorted_by_views)
        if median_views and video["views"] <= median_views * 0.5
    ]

    return {
        "video_count": len(videos),
        "videos_with_views": len(view_values),
        "median_views": median_views,
        "average_views": int(sum(view_values) / len(view_values)) if view_values else 0,
        "top_videos": slim_videos(top_videos),
        "highlighted_videos": slim_videos(highlighted),
        "weak_videos": slim_videos(weak),
        "by_age": group_stats(videos, "age_group", ("0–30 días", "31–90 días", "Más de 90 días", "Sin fecha")),
        "by_format": group_stats(videos, "format", ("Shorts", "Breve (≤3 min)", "Largo (>3 min)", "Sin duración")),
    }


def group_stats(videos: list[dict[str, Any]], field: str, labels: tuple[str, ...]) -> list[dict[str, Any]]:
    result = []
    for label in labels:
        views = [video["views"] for video in videos if video.get(field) == label and isinstance(video.get("views"), int)]
        if views:
            result.append({"label": label, "count": len(views), "median_views": median(views)})
    return result


def slim_videos(videos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "title": video["title"],
            "url": video["url"],
            "views": video["views"],
            "date": video["date"],
            "duration": video["duration"],
        }
        for video in videos
    ]


def safe_slug(value: str | None, fallback: str = "youtube_channel") -> str:
    if not value:
        return fallback

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    return slug[:80] or fallback


def create_run_dir(output_dir: Path, channel_title: str | None) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = output_dir / f"{safe_slug(channel_title)}_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def write_outputs(
    run_dir: Path,
    channel_url: str,
    channel_info: dict[str, Any],
    videos: list[dict[str, Any]],
    stats: dict[str, Any],
) -> None:
    try:
        import pandas as pd
    except ModuleNotFoundError as exc:
        raise RuntimeError("Missing dependency: install pandas and openpyxl with pip.") from exc

    df = pd.DataFrame(videos)
    visible_columns = ["title", "url", "date", "views", "duration", "duration_seconds", "format", "age_days", "age_group"]
    export_columns = [*visible_columns, "description", "tags"]

    csv_path = run_dir / "videos.csv"
    excel_path = run_dir / "videos.xlsx"
    json_path = run_dir / "channel_analysis.json"
    summary_path = run_dir / "summary.txt"
    prompt_path = run_dir / "prompt_analysis.txt"

    df.to_csv(csv_path, index=False, columns=export_columns)

    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Videos", index=False, columns=export_columns)
        pd.DataFrame([stats_summary_row(stats)]).to_excel(
            writer, sheet_name="Summary", index=False
        )
        pd.DataFrame(stats["top_videos"]).to_excel(
            writer, sheet_name="Top Videos", index=False
        )
        pd.DataFrame(stats["highlighted_videos"]).to_excel(
            writer, sheet_name="Highlighted", index=False
        )
        pd.DataFrame(stats["weak_videos"]).to_excel(
            writer, sheet_name="Weak", index=False
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_url": channel_url,
        "channel": channel_payload(channel_info, channel_url, videos),
        "stats": stats,
        "videos": videos,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_path.write_text(build_summary(channel_info, stats), encoding="utf-8")
    prompt_path.write_text(build_prompt(channel_info, channel_url, stats, videos), encoding="utf-8")


def channel_payload(
    channel_info: dict[str, Any],
    channel_url: str,
    videos: list[dict[str, Any]],
) -> dict[str, Any]:
    dates = sorted(video["date"] for video in videos if video.get("date"))

    return {
        "title": channel_info.get("title"),
        "id": channel_info.get("id"),
        "url": channel_info.get("webpage_url") or channel_url,
        "description": clean_description(channel_info.get("description"), max_length=2000),
        "subscriber_count": parse_int(
            channel_info.get("channel_follower_count")
            or channel_info.get("subscriber_count")
            or channel_info.get("followers")
        ),
        "first_video_date": dates[0] if dates else None,
        "latest_video_date": dates[-1] if dates else None,
    }


def stats_summary_row(stats: dict[str, Any]) -> dict[str, Any]:
    return {
        "video_count": stats["video_count"],
        "videos_with_views": stats["videos_with_views"],
        "median_views": stats["median_views"],
        "average_views": stats["average_views"],
        "top_video_count": len(stats["top_videos"]),
        "highlighted_video_count": len(stats["highlighted_videos"]),
        "weak_video_count": len(stats["weak_videos"]),
    }


def build_summary(channel_info: dict[str, Any], stats: dict[str, Any]) -> str:
    lines = [
        f"Channel: {channel_info.get('title') or 'Unknown'}",
        f"Videos analyzed: {stats['video_count']}",
        f"Videos with view data: {stats['videos_with_views']}",
        f"Median views: {stats['median_views']:,}",
        f"Average views: {stats['average_views']:,}",
        "",
        "Top videos:",
        *format_video_lines(stats["top_videos"]),
        "",
        "Highlighted videos (at least 3x median views):",
        *format_video_lines(stats["highlighted_videos"]),
        "",
        "Weak videos (at most 0.5x median views):",
        *format_video_lines(stats["weak_videos"]),
        "",
    ]
    return "\n".join(lines)


def format_video_lines(videos: list[dict[str, Any]]) -> list[str]:
    if not videos:
        return ["- No videos found for this category."]

    return [
        f"- {video['title']} | {video['views']:,} views | {video['date'] or 'no date'} | {video['url']}"
        for video in videos
    ]


def build_prompt(
    channel_info: dict[str, Any],
    channel_url: str,
    stats: dict[str, Any],
    videos: list[dict[str, Any]],
) -> str:
    stats_json = json.dumps(stats, ensure_ascii=False, indent=2)
    video_rows = "\n".join(format_prompt_video_row(index, video) for index, video in enumerate(videos, 1))
    channel_data = channel_payload(channel_info, channel_url, videos)
    channel_json = json.dumps(channel_data, ensure_ascii=False, indent=2)

    return f"""Actúa como analista de contenido de YouTube. Analiza los datos proporcionados y escribe en español un informe útil para crear contenido original.

REGLAS DE ANÁLISIS:
- Distingue datos observados de hipótesis. No atribuyas causas, emociones o intención al público como hechos comprobados.
- Las visualizaciones son una señal parcial: la antigüedad, el formato y los datos ausentes pueden alterar la comparación.
- Compara también las medianas de los grupos de antigüedad y duración incluidos en el resumen. No presentes duración breve como Short confirmado.
- Cita títulos y URL de vídeos concretos al justificar cada patrón. Indica cuando faltan datos suficientes.
- Extrae estructuras reutilizables; no propongas copiar títulos o contenido literalmente.
- Escribe como máximo 1.200 palabras con encabezados, párrafos y listas simples. No uses tablas ni emojis.
- Si la muestra es pequeña, reduce el informe y limita las conclusiones a lo que pueda sostenerse.
- Empieza con el encabezado "## Resumen ejecutivo" y exactamente tres viñetas con hallazgos útiles y su grado de certeza.

DATOS DEL CANAL:
{channel_json}

RESUMEN CUANTITATIVO:
{stats_json}

LISTA COMPLETA DE VIDEOS:
{video_rows}

ANALISIS QUE NECESITO:
1) RENDIMIENTO GENERAL
- Revisa la mediana de vistas del canal.
- Compara los tramos de antigüedad y los formatos disponibles; indica cuándo hay pocos vídeos para comparar.
- Identifica los videos destacados, usando como referencia los que tienen 3x o mas vistas que la mediana.
- Identifica los videos flojos, usando como referencia los que tienen como máximo el 50% de la mediana.

2) PATRONES DE TITULOS EXITOSOS
- Estructuras que se repiten.
- Palabras o frases frecuentes.
- Longitud tipica de los titulos.
- Emociones que despiertan.
- Que tienen en comun los destacados que no tienen los flojos.

3) TEMAS QUE FUNCIONAN
- Agrupa los videos por tematicas.
- Ordena las tematicas por rendimiento promedio.
- Identifica temas que la audiencia probablemente quiere pero el canal no ha tocado.

4) PATRONES DE PUBLICACION
- Frecuencia de publicacion.
- Dias o epocas con mejor rendimiento.
- Momentos donde el canal parece haber crecido y que cambio.

5) FORMULAS PARA REPLICAR
- 5 plantillas de titulos basadas en lo que funciona.
- Lista de palabras poderosas que usa este canal.
- Las 3 tematicas principales en las que deberia enfocarme.
- Errores a evitar basados en lo que no funciono.

Se especifico y basa todo en los datos. No quiero consejos genericos de YouTube.
"""


def format_prompt_video_row(index: int, video: dict[str, Any]) -> str:
    return (
        f"{index}. Titulo: {video['title']} | "
        f"Vistas: {format_prompt_value(video.get('views'))} | "
        f"Fecha: {format_prompt_value(video.get('date'))} | "
        f"Duracion: {format_prompt_value(video.get('duration'))} | "
        f"URL: {video['url']}"
    )


def format_prompt_value(value: Any) -> str:
    if value is None or value == "":
        return "sin dato"
    if isinstance(value, int):
        return f"{value:,}"

    return str(value)


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    print(f"Fetching channel data from: {args.channel_url}")
    run_dir, stats, videos = analyze_channel(args.channel_url, output_dir, args.limit)

    print(f"Analyzed {len(videos)} videos.")
    print(f"Median views: {stats['median_views']:,}")
    print(f"Output directory: {run_dir}")
    return 0


def analyze_channel(
    channel_url: str,
    output_dir: Path = OUTPUT_ROOT,
    limit: int | None = None,
    on_status: Callable[[str, str], None] | None = None,
) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    if on_status:
        on_status("connect", "Conectando con el canal público de YouTube.")
    channel_info = fetch_channel(channel_url, limit, on_status)
    entries = collect_entries(channel_info)
    videos = [normalize_video(entry) for entry in entries if is_video_entry(entry)]
    videos = [video for video in videos if video["url"]]

    if not videos:
        raise RuntimeError("No videos were found for the provided channel URL.")

    if on_status:
        on_status("prepare", f"Organizando {len(videos)} vídeos y calculando sus métricas.")
    stats = build_stats(videos)
    run_dir = create_run_dir(output_dir, channel_info.get("title"))
    if on_status:
        on_status("save", "Guardando CSV, Excel, JSON y resumen del canal.")
    write_outputs(run_dir, channel_url, channel_info, videos, stats)
    return run_dir, stats, videos


if __name__ == "__main__":
    raise SystemExit(main())
