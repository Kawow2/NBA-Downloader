"""Fournisseur « Movix » (https://movix.miami, alias https://movix.taxi) —
films & séries en **français** (VF, parfois VOSTFR), sans clé AllDebrid.

Comme moviepluto, Movix n'héberge aucune vidéo : c'est une façade à base
d'identifiants **TMDB** (`https://movix.miami/watch/movie/671` = Harry Potter,
id TMDB 671 ; `https://movix.miami/watch/tv/1399/1/1` = Game of Thrones S01E01).
La recherche / les saisons / épisodes viennent de l'API TMDB (clé gratuite
partagée avec moviepluto, `films_tmdb_key`), ou directement d'une URL collée
(l'id TMDB y figure, jouable sans clé).

Lecteurs
--------
Movix agrège des **lecteurs tiers** via sa propre API JSON (`api.movix.taxi`,
sans clé) :

- ``/api/tmdb/movie/{id}`` renvoie, pour un film, une liste de lecteurs nommés
  (uqload, lulustream, filemoon, voe, vidmoly…) avec un libellé de qualité et la
  mention « PAS DE PUBLICITE » ou « contient des publicités » ;
- ``/api/links/movie/{id}`` et ``/api/links/tv/{id}`` renvoient les embeds du
  réseau Movix (embedorigin, vidara, neocine…), les seuls disponibles pour les
  séries.

La plupart de ces hébergeurs sont déjà gérés par les extracteurs du projet
(``src/utils/extract/…``) : ``download_part`` capte alors le flux côté serveur,
**sans navigateur et sans jamais ouvrir de pub** (les « pubs » de Movix sont de
simples pop-ups déclenchées par un clic sur le site, que l'on contourne en
lisant l'API). On privilégie donc les hébergeurs connus et sans publicité.
"""
import re
from urllib.parse import urlparse

import requests

from src.var import DEFAULT_USER_AGENT, print_status
from src.utils.config.config import get_setting
from src.films.media import Source
from src.films import tmdb
from src.nba.downloader import EXTRACTOR_HOSTS

DEFAULT_SITE_URL = "https://movix.miami"
DEFAULT_API_URL = "https://api.movix.taxi"

# /watch/movie/<id>                      -> film
# /watch/tv/<id>/<saison>/<épisode>      -> série (saison/épisode optionnels)
_WATCH_RE = re.compile(r"/watch/(movie|tv)/(\d+)(?:/(\d+))?(?:/(\d+))?", re.I)

# Nombre maxi de lecteurs proposés par titre (les hébergeurs inconnus essayés
# via yt-dlp sont lents à échouer : on garde les meilleurs en tête, on plafonne).
_MAX_SOURCES = 12

# Réputation de qualité par hébergeur (les libellés Movix ne donnent pas la
# résolution) : >0 = sert souvent du 1080p, <0 = plutôt 720p ou moins. Sert à
# ce que l'« auto » prenne le lecteur le plus net d'abord.
_HOST_QUALITY = {
    "filemoon": 2, "voe": 2, "vidoza": 2, "darkibox": 2, "wishonly": 2,
    "wish": 2, "streamwish": 2, "bigwarp": 2, "emmmmbed": 2, "vidhide": 2,
    "vidmoly": 1, "dingtezuni": 0,
    "uqload": -1, "lulustream": -1, "luluvdo": -1, "waaw": -1, "netu": -1,
    "veev": -1, "listeamed": -1, "vidguard": -1,
}

_HD_RE = re.compile(r"\b(4k|2160|uhd)\b", re.I)
_FHD_RE = re.compile(r"\b(1080|fhd)\b|\bhd\b", re.I)
_SD_RE = re.compile(r"\b(480|360|sd)\b", re.I)


def _quality_rank(url, quality):
    """Note de qualité attendue d'un lecteur : indices du libellé Movix
    (« HD », « 4K »…) + réputation de l'hébergeur. Plus c'est haut, mieux c'est."""
    host = (urlparse(url).hostname or "").lower()
    q = str(quality or "")
    rank = 0
    if _HD_RE.search(q):
        rank += 4
    elif _FHD_RE.search(q):
        rank += 2
    elif _SD_RE.search(q):
        rank -= 2
    for name, r in _HOST_QUALITY.items():
        if name in host:
            rank += r
            break
    return rank


def parse_watch_url(url):
    """(type, id, saison, épisode) depuis une URL Movix, ex.
    'https://movix.miami/watch/tv/1399/1/1' -> ('tv', 1399, 1, 1), ou None.
    '.../watch/movie/671' -> ('movie', 671, None, None)."""
    if not url:
        return None
    m = _WATCH_RE.search(url)
    if not m:
        return None
    mtype = m.group(1).lower()
    tmdb_id = int(m.group(2))
    season = int(m.group(3)) if m.group(3) else None
    episode = int(m.group(4)) if m.group(4) else None
    return mtype, tmdb_id, season, episode


def _movix_lang(*labels):
    """'VF' / 'VOSTFR' / None déduit des libellés Movix (« French »,
    « VOSTFR »…)."""
    s = " ".join(str(x or "") for x in labels).lower()
    if "vostfr" in s or "vost" in s or re.search(r"\bvo\b", s) or "sous-titr" in s:
        return "VOSTFR"
    if "french" in s or "truefrench" in s or re.search(r"\bvff?\b", s) or "multi" in s:
        return "VF"
    return None


def _known_host(url):
    host = (urlparse(url).hostname or "").lower()
    return any(h in host for h in EXTRACTOR_HOSTS)


class Movix:
    name = "movix"
    label = "Movix (VF)"
    debrid = None

    def __init__(self, session=None):
        self.base = (get_setting("films_movix_site_url") or DEFAULT_SITE_URL).rstrip("/")
        self.api = (get_setting("films_movix_api_url") or DEFAULT_API_URL).rstrip("/")
        self.tmdb_key = (get_setting("films_tmdb_key") or "").strip() or None
        self.session = session or self._make_session()
        self._cf_warned = False

    def _make_session(self):
        # L'API Movix est derrière Cloudflare : comme zone-telechargement, on
        # imite un vrai navigateur (curl_cffi, déjà requis par le projet) sinon
        # Cloudflare renvoie une page de défi à la place du JSON.
        try:
            from curl_cffi import requests as creq
            return creq.Session(impersonate="chrome")
        except Exception:
            s = requests.Session()
            s.headers["User-Agent"] = DEFAULT_USER_AGENT
            return s

    # ------------------------------------------------------------- API Movix
    def _api_get(self, path, params=None):
        headers = {
            "Origin": self.base,
            "Referer": self.base + "/",
            "Accept": "application/json",
        }
        try:
            r = self.session.get(self.api + path, params=params, headers=headers, timeout=25)
        except Exception as e:
            print_status(f"Movix injoignable : {str(e)[:100]}", "warning")
            return None
        ct = (r.headers.get("content-type") or "").lower()
        if r.status_code >= 400 or "application/json" not in ct:
            # 403 + page HTML = défi Cloudflare (fréquent depuis une IP de
            # datacenter / VPN). On le signale une fois, clairement.
            if (r.status_code == 403 or "text/html" in ct) and not self._cf_warned:
                self._cf_warned = True
                print_status("Movix a répondu par un défi Cloudflare (pas de JSON). "
                             "Vérifie que curl_cffi est installé (pip install curl_cffi) ; "
                             "depuis certaines IP (VPN, datacenter) Cloudflare bloque malgré tout.", "warning")
            return None
        try:
            return r.json()
        except ValueError:
            return None

    # ---------------------------------------------------- recherche / métadonnées
    def search(self, query, kind=None):
        if not self.tmdb_key:
            print_status("Recherche Movix indisponible (pas de clé TMDB). "
                         "Colle une URL Movix, ou configure une clé TMDB (--tmdb-key).", "warning")
            return []
        out = tmdb.tmdb_search(self.tmdb_key, query, kind=kind, limit=40 if kind else 20)
        for m in out:
            m.provider = self
        return out

    def details(self, media):
        return tmdb.tmdb_details(self.tmdb_key, media)

    def episodes(self, media, season):
        return tmdb.tmdb_episodes(self.tmdb_key, media, season)

    # ---------------------------------------------------------------- lecteurs
    def _add(self, out, seen, url, quality=None, language=None):
        """Construit une Source Movix (dédoublonnée) et l'ajoute à `out`."""
        if not url or not isinstance(url, str):
            return
        url = url.strip()
        if not url.startswith("http") or url in seen:
            return
        seen.add(url)
        lang = _movix_lang(quality, language) or "VF"
        # Les libellés Movix (« Vidéo HD », « Vidéo 8 »…) ne sont pas des
        # résolutions fiables : on les garde pour l'affichage mais on ne les
        # laisse pas fausser le tri (height=0), pour que la priorité
        # hébergeur-connu / sans-pub reste décisive.
        src = Source(url, lang=lang)
        if quality:
            src.quality = str(quality)
        src.provider = self
        src.page_referer = self.base + "/"
        src._movix_known = _known_host(url)
        # Hébergeur sans extracteur dédié (embeds propres à Movix : embedorigin,
        # vidara…) : on le capte dans un navigateur headless plutôt que via
        # yt-dlp, qui ne les connaît pas. Les hébergeurs connus restent en
        # extraction directe (rapide, sans navigateur).
        src.needs_resolve = not src._movix_known
        q = (quality or "").lower()
        src._movix_noad = ("pas de pub" in q) or ("publicit" not in q)
        src._movix_rank = _quality_rank(url, quality)
        out.append(src)

    def _movie_sources(self, media):
        out, seen = [], set()
        data = self._api_get(f"/api/tmdb/movie/{media.id}") or {}
        for p in data.get("player_links") or []:
            if isinstance(p, dict):
                self._add(out, seen, p.get("decoded_url") or p.get("url"),
                          quality=p.get("quality"), language=p.get("language"))
        links = (self._api_get(f"/api/links/movie/{media.id}") or {}).get("data") or {}
        for link in links.get("links") or []:
            self._add(out, seen, link.get("url") if isinstance(link, dict) else link)
        return out

    def available_episodes(self, media):
        """[(saison, épisode)] disponibles sur Movix pour cette série (via
        api/links/tv), triés et dédoublonnés — sans clé TMDB."""
        if not media.is_series:
            return []
        data = (self._api_get(f"/api/links/tv/{media.id}") or {}).get("data") or []
        eps = set()
        for entry in data if isinstance(data, list) else []:
            if not isinstance(entry, dict) or not entry.get("links"):
                continue
            s, e = entry.get("season_number"), entry.get("episode_number")
            if s is None or e is None:
                continue
            try:
                eps.add((int(s), int(e)))
            except (TypeError, ValueError):
                continue
        return sorted(eps)

    def _tv_sources(self, media, season, episode):
        if season is None or episode is None:
            return []
        out, seen = [], set()
        data = (self._api_get(f"/api/links/tv/{media.id}") or {}).get("data") or []
        for entry in data if isinstance(data, list) else []:
            if not isinstance(entry, dict):
                continue
            if int(entry.get("season_number") or -1) != int(season):
                continue
            if int(entry.get("episode_number") or -1) != int(episode):
                continue
            for link in entry.get("links") or []:
                self._add(out, seen, link.get("url") if isinstance(link, dict) else link)
        return out

    def sources(self, media, season=None, episode=None):
        """Lecteurs Movix pour ce film / cet épisode, hébergeurs connus et sans
        publicité en tête. `download_part` tente ensuite l'extraction."""
        if media.is_series:
            out = self._tv_sources(media, season, episode)
        else:
            out = self._movie_sources(media)
        # Priorité : hébergeur dont on a l'extracteur (rapide, fiable, sans
        # navigateur), puis meilleure qualité attendue, puis « sans pub ».
        out.sort(key=lambda s: (not getattr(s, "_movix_known", False),
                                -getattr(s, "_movix_rank", 0),
                                not getattr(s, "_movix_noad", True)))
        return out[:_MAX_SOURCES]
