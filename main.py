"""Notificador de nuevos videos y directos de YouTube hacia Discord vía Webhook."""

from __future__ import annotations

import html
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import feedparser
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

STATE_FILE = Path(__file__).resolve().parent / "state.json"
RSS_URL_TEMPLATE = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
LIVE_URL_TEMPLATE = "https://www.youtube.com/channel/{channel_id}/live"
WATCH_URL_TEMPLATE = "https://www.youtube.com/watch?v={video_id}"
THUMBNAIL_URL_TEMPLATE = "https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"

HTTP_TIMEOUT = 15
MAX_CANDIDATE_CHECKS = 5
COLOR_LIVE = 0xFF0000
COLOR_VIDEO = 0x5865F2

PLAYER_RESPONSE_RE = re.compile(
    r'(?:var\s+ytInitialPlayerResponse|window\[["\']ytInitialPlayerResponse["\']\])\s*=\s*(?=\{)'
)


def build_session() -> requests.Session:
    """Crea una sesión HTTP configurada para YouTube y Discord."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }
    )
    # Evita redirecciones de consentimiento GDPR en runners europeos sin enviar la cookie a Discord.
    session.cookies.set("CONSENT", "YES+cb", domain=".youtube.com")
    return session


def load_state(path: Path) -> dict[str, str | None]:
    """Carga el último video_id y live_id notificados desde state.json."""
    default_state: dict[str, str | None] = {"last_video_id": None, "last_live_id": None}
    if not path.exists():
        return default_state

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("No se pudo leer %s (%s); se usará estado inicial vacío.", path, exc)
        return default_state

    if not isinstance(data, dict):
        return default_state

    last_video_id = data.get("last_video_id")
    last_live_id = data.get("last_live_id")
    return {
        "last_video_id": last_video_id if isinstance(last_video_id, str) and last_video_id else None,
        "last_live_id": last_live_id if isinstance(last_live_id, str) and last_live_id else None,
    }


def save_state(path: Path, state: dict[str, str | None]) -> None:
    """Guarda el estado actualizado en state.json."""
    payload = {
        "last_video_id": state.get("last_video_id"),
        "last_live_id": state.get("last_live_id"),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def extract_player_response(html_text: str) -> dict[str, Any] | None:
    """Extrae y decodifica el objeto ytInitialPlayerResponse desde el HTML de YouTube."""
    match = PLAYER_RESPONSE_RE.search(html_text)
    if not match:
        return None

    decoder = json.JSONDecoder()
    try:
        obj, _ = decoder.raw_decode(html_text, match.end())
    except (json.JSONDecodeError, ValueError):
        return None

    return obj if isinstance(obj, dict) else None


def _classify_player_response(player_data: dict[str, Any]) -> str:
    """Clasifica el contenido de ytInitialPlayerResponse en 'live', 'upcoming' o 'video'."""
    video_details = player_data.get("videoDetails") or {}
    playability = player_data.get("playabilityStatus") or {}
    live_details = (
        (player_data.get("microformat") or {})
        .get("playerMicroformatRenderer", {})
        .get("liveBroadcastDetails")
        or {}
    )

    is_upcoming = bool(video_details.get("isUpcoming"))
    status = str(playability.get("status") or "")
    is_live = bool(video_details.get("isLive")) or bool(live_details.get("isLiveNow"))

    if is_upcoming or status == "LIVE_STREAM_OFFLINE":
        return "upcoming"
    if is_live:
        return "live"
    return "video"


def _classify_html_fallback(html_text: str) -> str:
    """Clasificación de respaldo basada en marcadores JSON directos en HTML."""
    if re.search(r'"isUpcoming"\s*:\s*true', html_text) or re.search(
        r'"status"\s*:\s*"LIVE_STREAM_OFFLINE"', html_text
    ):
        return "upcoming"
    if re.search(r'"isLive(?:Now)?"\s*:\s*true', html_text):
        return "live"
    return "video"


def _extract_canonical_video_id(html_text: str) -> str | None:
    """Extrae el video_id de la etiqueta <link rel='canonical'>."""
    for link_tag in re.findall(r"<link\b[^>]*>", html_text, flags=re.IGNORECASE):
        if re.search(r'\brel=["\']canonical["\']', link_tag, flags=re.IGNORECASE):
            href_match = re.search(
                r'\bhref=["\']https?://(?:www\.)?youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})',
                link_tag,
            )
            if href_match:
                return href_match.group(1)
    return None


def _extract_html_title(html_text: str) -> str:
    """Obtiene el título desde meta og:title o <title> como respaldo."""
    for meta_tag in re.findall(r"<meta\b[^>]*>", html_text, flags=re.IGNORECASE):
        if re.search(r'\bproperty=["\']og:title["\']', meta_tag, flags=re.IGNORECASE):
            content_match = re.search(r'\bcontent=["\']([^"\']+)["\']', meta_tag, flags=re.IGNORECASE)
            if content_match:
                return html.unescape(content_match.group(1)).strip()

    title_match = re.search(r"<title[^>]*>(.*?)</title>", html_text, flags=re.IGNORECASE | re.DOTALL)
    if title_match:
        cleaned = html.unescape(title_match.group(1)).strip()
        cleaned = re.sub(r"\s*-\s*YouTube\s*$", "", cleaned).strip()
        if cleaned:
            return cleaned

    return "Directo en vivo"


def extract_live_info_from_html(
    html_text: str,
    expected_channel_id: str | None = None,
) -> dict[str, str] | None:
    """Detecta si el HTML corresponde a un directo activo y devuelve sus metadatos."""
    player_data = extract_player_response(html_text)
    if player_data is not None:
        video_details = player_data.get("videoDetails") or {}
        video_id = video_details.get("videoId")
        channel_id = video_details.get("channelId")

        if expected_channel_id and channel_id and channel_id != expected_channel_id:
            return None
        if not video_id or _classify_player_response(player_data) != "live":
            return None

        return {
            "id": str(video_id),
            "title": str(video_details.get("title") or "Directo en vivo").strip(),
            "url": WATCH_URL_TEMPLATE.format(video_id=video_id),
            "channel": str(video_details.get("author") or "").strip(),
        }

    # Respaldo si YouTube cambia o fragmenta ytInitialPlayerResponse.
    if _classify_html_fallback(html_text) != "live":
        return None

    video_id = _extract_canonical_video_id(html_text)
    if not video_id:
        return None

    return {
        "id": video_id,
        "title": _extract_html_title(html_text),
        "url": WATCH_URL_TEMPLATE.format(video_id=video_id),
        "channel": "",
    }


def fetch_active_live(session: requests.Session, channel_id: str) -> dict[str, str] | None:
    """Consulta la URL /live del canal para detectar transmisiones activas."""
    url = LIVE_URL_TEMPLATE.format(channel_id=channel_id)
    response = session.get(url, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    return extract_live_info_from_html(response.text, expected_channel_id=channel_id)


def _extract_rss_video_id(entry: dict[str, Any]) -> str | None:
    """Obtiene el video_id de una entrada RSS de YouTube."""
    yt_video_id = entry.get("yt_videoid")
    if isinstance(yt_video_id, str) and yt_video_id.strip():
        return yt_video_id.strip()

    raw_id = str(entry.get("id") or "")
    if raw_id.startswith("yt:video:"):
        candidate = raw_id.split("yt:video:", 1)[1].strip()
        if candidate:
            return candidate

    link = str(entry.get("link") or "")
    match = re.search(r"(?:[?&]v=|/shorts/)([a-zA-Z0-9_-]{11})", link)
    return match.group(1) if match else None


def fetch_rss_videos(session: requests.Session, channel_id: str) -> list[dict[str, str]]:
    """Descarga y parsea el feed RSS del canal de YouTube."""
    url = RSS_URL_TEMPLATE.format(channel_id=channel_id)
    response = session.get(url, timeout=HTTP_TIMEOUT)
    response.raise_for_status()

    parsed = feedparser.parse(response.content)
    feed_channel = str(parsed.feed.get("title") or "").strip() if hasattr(parsed, "feed") else ""

    videos: list[dict[str, str]] = []
    for entry in getattr(parsed, "entries", []):
        video_id = _extract_rss_video_id(entry)
        if not video_id:
            continue

        videos.append(
            {
                "id": video_id,
                "title": str(entry.get("title") or "Nuevo video").strip(),
                "url": str(entry.get("link") or WATCH_URL_TEMPLATE.format(video_id=video_id)).strip(),
                "channel": str(entry.get("author") or feed_channel).strip(),
                "published": str(entry.get("published") or "").strip(),
            }
        )

    return videos


def inspect_video_status(session: requests.Session, video_id: str) -> str:
    """Comprueba si un video candidato del RSS es directo, próximo estreno/live o video normal."""
    url = WATCH_URL_TEMPLATE.format(video_id=video_id)
    try:
        response = session.get(url, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("No se pudo verificar el estado de %s (%s); se asume video normal.", video_id, exc)
        return "video"

    player_data = extract_player_response(response.text)
    if player_data is not None:
        return _classify_player_response(player_data)
    return _classify_html_fallback(response.text)


def format_mention(role_id: str) -> tuple[str, dict[str, Any]]:
    """Formatea la mención opcional de Discord y su configuración allowed_mentions."""
    cleaned = (role_id or "").strip()
    if not cleaned:
        return "", {"parse": []}

    lowered = cleaned.lower()
    if lowered in {"@everyone", "everyone"}:
        return "@everyone", {"parse": ["everyone"]}
    if lowered in {"@here", "here"}:
        return "@here", {"parse": ["everyone"]}

    role_match = re.fullmatch(r"(?:<@&)?(\d+)>?", cleaned)
    if role_match:
        numeric_id = role_match.group(1)
        return f"<@&{numeric_id}>", {"roles": [numeric_id]}

    return cleaned, {"parse": ["everyone", "roles", "users"]}


def send_discord_notification(
    session: requests.Session,
    webhook_url: str,
    item: dict[str, str],
    is_live: bool,
    role_id: str = "",
) -> None:
    """Envía un Embed limpio a Discord vía Webhook."""
    mention_text, allowed_mentions = format_mention(role_id)
    video_id = item["id"]
    raw_title = (item.get("title") or ("Directo en vivo" if is_live else "Nuevo video")).strip()
    title = raw_title if len(raw_title) <= 256 else raw_title[:253] + "..."
    channel = (item.get("channel") or "").strip()
    url = item.get("url") or WATCH_URL_TEMPLATE.format(video_id=video_id)
    thumbnail_url = THUMBNAIL_URL_TEMPLATE.format(video_id=video_id)

    if is_live:
        headline = "🔴 **¡Directo en vivo!**"
        author_name = f"🔴 Directo en Vivo • {channel}" if channel else "🔴 Directo en Vivo"
        description = f"¡El canal acaba de iniciar una transmisión en directo!\n\n👉 [Ver directo en YouTube]({url})"
        color = COLOR_LIVE
        footer_text = "YouTube • Directo en Vivo"
        timestamp = datetime.now(timezone.utc).isoformat()
    else:
        headline = "🎬 **¡Nuevo video disponible!**"
        author_name = f"🎬 Nuevo Video • {channel}" if channel else "🎬 Nuevo Video"
        description = f"Se acaba de publicar un nuevo video en el canal.\n\n👉 [Ver video en YouTube]({url})"
        color = COLOR_VIDEO
        footer_text = "YouTube • Nuevo Video"
        timestamp = item.get("published") or datetime.now(timezone.utc).isoformat()

    content = f"{mention_text} {headline}".strip() if mention_text else headline

    payload = {
        "content": content,
        "allowed_mentions": allowed_mentions,
        "embeds": [
            {
                "author": {"name": author_name},
                "title": title,
                "url": url,
                "description": description,
                "color": color,
                "image": {"url": thumbnail_url},
                "footer": {"text": footer_text},
                "timestamp": timestamp,
            }
        ],
    }

    response = session.post(webhook_url, json=payload, timeout=HTTP_TIMEOUT)
    response.raise_for_status()


def main() -> int:
    """Punto de entrada principal."""
    channel_id = os.environ.get("YOUTUBE_CHANNEL_ID", "").strip()
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    role_id = os.environ.get("DISCORD_ROLE_ID", "").strip()

    if not channel_id or not webhook_url:
        logger.error("Faltan variables obligatorias: YOUTUBE_CHANNEL_ID y/o DISCORD_WEBHOOK_URL.")
        return 1

    session = build_session()
    state = load_state(STATE_FILE)
    previous_live_id = state["last_live_id"]

    # 1. Revisar si hay un directo en vivo activo en /live
    active_live: dict[str, str] | None = None
    live_error = False
    try:
        active_live = fetch_active_live(session, channel_id)
    except requests.RequestException as exc:
        live_error = True
        logger.warning("Error consultando /live: %s", exc)

    if active_live and active_live["id"] != state["last_live_id"]:
        logger.info("Nuevo directo detectado: %s (%s)", active_live["title"], active_live["id"])
        try:
            send_discord_notification(session, webhook_url, active_live, is_live=True, role_id=role_id)
        except requests.RequestException as exc:
            logger.error("Error enviando notificación de directo a Discord: %s", exc)
            return 1
        state["last_live_id"] = active_live["id"]
        save_state(STATE_FILE, state)

    # 2. Revisar el feed RSS para nuevos videos
    rss_videos: list[dict[str, str]] = []
    rss_error = False
    try:
        rss_videos = fetch_rss_videos(session, channel_id)
    except requests.RequestException as exc:
        rss_error = True
        logger.warning("Error consultando el feed RSS: %s", exc)

    if live_error and rss_error:
        logger.error("Fallaron tanto la consulta /live como el feed RSS.")
        return 1

    known_live_ids = {
        live_id
        for live_id in (
            previous_live_id,
            state["last_live_id"],
            active_live["id"] if active_live else None,
        )
        if live_id
    }

    rss_ids = [video["id"] for video in rss_videos]
    last_video_id = state["last_video_id"]
    is_initial_or_missing = not (last_video_id and last_video_id in rss_ids)

    if not is_initial_or_missing:
        last_index = rss_ids.index(last_video_id)
        candidates = list(reversed(rss_videos[:last_index]))[:MAX_CANDIDATE_CHECKS]
    else:
        candidates = rss_videos[:MAX_CANDIDATE_CHECKS]

    for candidate in candidates:
        video_id = candidate["id"]
        if video_id in known_live_ids:
            logger.info("Omitiendo %s en RSS para no duplicar aviso de directo.", video_id)
            continue

        status = inspect_video_status(session, video_id)
        if status == "live":
            if video_id != state["last_live_id"]:
                logger.info("Directo detectado desde RSS: %s (%s)", candidate["title"], video_id)
                try:
                    send_discord_notification(session, webhook_url, candidate, is_live=True, role_id=role_id)
                except requests.RequestException as exc:
                    logger.error("Error enviando notificación de directo a Discord: %s", exc)
                    return 1
                state["last_live_id"] = video_id
                known_live_ids.add(video_id)
                save_state(STATE_FILE, state)
            continue

        if status == "upcoming":
            logger.info("Omitiendo %s porque es un estreno o directo programado aún inactivo.", video_id)
            continue

        logger.info("Nuevo video detectado: %s (%s)", candidate["title"], video_id)
        try:
            send_discord_notification(session, webhook_url, candidate, is_live=False, role_id=role_id)
        except requests.RequestException as exc:
            logger.error("Error enviando notificación de video a Discord: %s", exc)
            return 1

        state["last_video_id"] = video_id
        save_state(STATE_FILE, state)
        if is_initial_or_missing:
            break

    return 0


if __name__ == "__main__":
    sys.exit(main())
