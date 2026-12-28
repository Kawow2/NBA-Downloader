"""Petit client TMDB partagé (recherche / détails / saisons / épisodes).

Les façades de streaming à base d'identifiants TMDB (moviepluto, movix…) tirent
toutes leurs métadonnées de l'API TMDB : clé gratuite (`films_tmdb_key`), même
endpoints. Ce module factorise ces appels pour les fournisseurs qui en ont
besoin ; chacun reste libre de rattacher les résultats à lui-même
(`media.provider = self`).
"""
import requests

from src.var import DEFAULT_USER_AGENT, print_status
from src.films.media import Media, Episode, seasons_from

TMDB_API = "https://api.themoviedb.org/3"


def tmdb_get(key, path, params=None, timeout=20):
    """Appel GET TMDB -> JSON (ou None). Signale une clé refusée (401)."""
    if not key:
        return None
    p = {"api_key": key, "language": "fr-FR"}
    if params:
        p.update(params)
    try:
        r = requests.get(TMDB_API + path, params=p, timeout=timeout,
                         headers={"User-Agent": DEFAULT_USER_AGENT})
    except requests.RequestException as e:
        print_status(f"TMDB injoignable : {str(e)[:100]}", "error")
        return None
    if r.status_code == 401:
        print_status("Clé TMDB refusée (401). Vérifie films_tmdb_key / --tmdb-key.", "error")
        return None
    if r.status_code >= 400:
        return None
    try:
        return r.json()
    except ValueError:
        return None


def tmdb_search(key, query, kind=None, limit=20):
    """Recherche multi (films + séries) -> [Media] (sans provider rattaché).
    `kind` ('movie'/'tv') ne garde que ce type."""
    data = tmdb_get(key, "/search/multi", {"query": query, "page": 1})
    out = []
    for item in (data or {}).get("results") or []:
        if not isinstance(item, dict) or item.get("media_type") not in ("movie", "tv"):
            continue
        if not item.get("id"):
            continue
        m = Media(item)
        if kind and m.media_type != kind:
            continue
        out.append(m)
        if len(out) >= limit:
            break
    return out


def tmdb_details(key, media):
    """(Media enrichi, [Season]) depuis les détails TMDB, ou (media, []) si la
    clé manque / TMDB ne répond pas."""
    if not key:
        return media, []
    path = f"/tv/{media.id}" if media.is_series else f"/movie/{media.id}"
    data = tmdb_get(key, path)
    if not data:
        return media, []
    merged = Media(data, media_type=media.media_type)
    if merged.title in ("?", None):
        merged.title = media.title
    merged.year = merged.year or media.year
    for attr in ("pinned_season", "pinned_episode"):
        if hasattr(media, attr):
            setattr(merged, attr, getattr(media, attr))
    seasons = seasons_from(data) if merged.is_series else []
    return merged, seasons


def tmdb_episodes(key, media, season):
    """[Episode] d'une saison depuis TMDB, triés par numéro."""
    if not key:
        return []
    data = tmdb_get(key, f"/tv/{media.id}/season/{season}")
    eps = []
    for e in (data or {}).get("episodes") or []:
        num = e.get("episode_number")
        if num is None:
            continue
        eps.append(Episode(season, int(num), e.get("name") or e.get("title")))
    eps.sort(key=lambda e: e.number)
    return eps
