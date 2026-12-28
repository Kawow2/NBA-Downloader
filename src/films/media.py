"""Modèles communs aux fournisseurs films & séries (zone-telechargement,
moviepluto) : média, saison, épisode et source vidéo, avec la déduction de la
qualité et de la langue depuis un libellé ou une URL.
"""
import re

from src.nba.site import host_display_name


def _year_of(date_str):
    m = re.search(r"(19|20)\d{2}", str(date_str or ""))
    return m.group(0) if m else None


class Media:
    """Un film ou une série renvoyé par la recherche / les détails."""

    def __init__(self, data, media_type=None):
        self.raw = data or {}
        self.id = self.raw.get("id") or self.raw.get("tmdb_id")
        mt = media_type or self.raw.get("media_type")
        if not mt:
            # Les détails ne renvoient pas media_type : une série a des
            # saisons / une date de 1re diffusion, un film un titre + date de
            # sortie.
            mt = "tv" if (self.raw.get("seasons") or self.raw.get("first_air_date")
                          or (self.raw.get("name") and not self.raw.get("title"))) else "movie"
        self.media_type = mt
        self.title = (self.raw.get("title") or self.raw.get("name")
                      or self.raw.get("original_title") or self.raw.get("original_name") or "?")
        self.year = _year_of(self.raw.get("release_date") or self.raw.get("first_air_date"))
        self.overview = self.raw.get("overview") or ""

    @property
    def is_series(self):
        return self.media_type == "tv"

    def __repr__(self):
        return f"Media({self.media_type}, {self.id}, {self.title!r}, {self.year})"


class Season:
    def __init__(self, number, episode_count=None, name=None):
        self.number = number
        self.episode_count = episode_count
        self.name = name


class Episode:
    def __init__(self, season, number, title=None):
        self.season = season
        self.number = number
        self.title = title


class Source:
    """Un lecteur vidéo : une URL (iframe d'hébergeur ou flux direct), avec sa
    qualité et sa langue quand on arrive à les déduire (du JSON ou de l'URL)."""

    def __init__(self, url, label=None, quality=None, lang=None):
        self.url = url
        self.host = host_display_name(url)
        # Qualité : champ explicite du JSON, sinon devinée depuis l'URL.
        q_label, q_height = _quality_from(quality)
        if not q_height:
            q_label, q_height = _quality_from(url)
        if quality and not q_label:
            q_label = str(quality)
        self.quality = q_label
        self.height = q_height
        self.lang = (str(lang).upper() if lang else None) or _lang_from(url) or _lang_from(label or "")
        self.label = label or self.host

    def describe(self):
        bits = [self.host]
        if self.quality:
            bits.append(self.quality)
        if self.lang:
            bits.append(self.lang)
        return " · ".join(bits)

    def __repr__(self):
        return f"Source({self.describe()}, {self.url})"


def seasons_from(data):
    """[Season] depuis les détails TMDB d'une série, triées par numéro."""
    seasons = []
    for s in (data or {}).get("seasons") or []:
        if not isinstance(s, dict) or s.get("season_number") is None:
            continue
        seasons.append(Season(int(s["season_number"]), s.get("episode_count"), s.get("name")))
    seasons.sort(key=lambda s: s.number)
    return seasons


# Qualité / langue : déduites d'un libellé JSON ou de l'URL.
_RES_PATTERNS = [
    (re.compile(r"(?<!\d)(2160|4k|uhd)(?!\d)", re.I), "2160p", 2160),
    (re.compile(r"(?<!\d)(1440|2k|qhd)(?!\d)", re.I), "1440p", 1440),
    (re.compile(r"(?<!\d)(1080|fhd)(?!\d)", re.I), "1080p", 1080),
    (re.compile(r"(?<!\d)(720)(?!\d)|\bhd\b", re.I), "720p", 720),
    (re.compile(r"(?<!\d)(480)(?!\d)|\bsd\b", re.I), "480p", 480),
    (re.compile(r"(?<!\d)(360)(?!\d)", re.I), "360p", 360),
]
_LANG_RE = re.compile(r"\b(vostfr|vost|vff|vfq|vf|truefrench|french|multi|vo)\b", re.I)


def _quality_from(text):
    """(libellé, hauteur) depuis un texte (ex. '1080p', 'HD', '.../1080/...'),
    ou (None, 0)."""
    t = str(text or "")
    for rx, label, height in _RES_PATTERNS:
        if rx.search(t):
            return label, height
    return None, 0


def _lang_from(text):
    m = _LANG_RE.search(str(text or ""))
    return m.group(1).upper() if m else None
