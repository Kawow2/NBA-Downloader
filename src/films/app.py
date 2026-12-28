"""Téléchargeur de films et de séries (Movix et zone-telechargement en VF,
moviepluto en VOSTFR) en .mp4 rangés pour Plex.

Lancé depuis le menu de main.py (src/launcher.py), ou directement :

    python main.py films                         menu Films & Séries
    python main.py films --search "Inception"    recherche directe
    python main.py films --url https://moviepluto.cc/watch/game-of-thrones/1399/1/1
    python main.py films --search "Chernobyl" --kind serie --season 1 --episodes 1-5

Le téléchargement réutilise tout le pipeline du module NBA (extracteurs
voe/uqload/filemoon/vidmoly/sibnet…, yt-dlp, multi-connexions, fusion,
faststart Plex).
"""
import argparse
import os
import re
import sys

import requests
from tqdm import tqdm

from src.var import Colors, DEFAULT_USER_AGENT, print_status, print_separator
from src.utils.config.config import get_setting, set_setting
from src.utils.check.check_ffmpeg_installed import check_ffmpeg_installed
from src.utils.check.check_folder import folder_problem
from src.utils.mp4_faststart import ensure_faststart, ensure_hvc1
from src.films.media import Media
from src.films import plex
from src.films import subtitles as subs
from src.nba import fast_http
from src.nba.downloader import download_part, configure, SETTINGS, ffmpeg_hint, temp_files

_VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".m4v", ".webm", ".mov")


def _already_downloaded(out_path):
    """Chemin d'un fichier vidéo déjà présent pour ce média (toute extension),
    ou None. Évite de retélécharger un .mkv (débrideur) nommé en .mp4."""
    base = os.path.splitext(out_path)[0]
    for ext in _VIDEO_EXTS:
        if os.path.exists(base + ext):
            return base + ext
    return None

FALLBACK_DEFAULT_DIR = os.path.join(os.path.expanduser("~"), "Videos", "Films")

_default_dir_override = None

# Préférence de langue de la session ('vf', 'vost', 'all' ou None). Fixée dans
# main() ; utilisée pour classer les lecteurs par langue (_ordered_sources).
_lang_pref = None

# Navigateur visible (pour la résolution des lecteurs moviepluto) ; fixé dans
# main() depuis --browser-visible.
_browser_visible = False


def default_dir():
    return _default_dir_override or get_setting("films_default_dir") or FALLBACK_DEFAULT_DIR


def banner():
    w = 62
    print(f"\n{Colors.HEADER}{Colors.BOLD}╔{'═' * w}╗\n║{'FILMS  &  SÉRIES  DOWNLOADER'.center(w)}║\n╚{'═' * w}╝{Colors.ENDC}")
    print(f"  {Colors.DIM}.mp4 prêts pour Plex{Colors.ENDC}\n")


def ask(prompt):
    try:
        return input(f"{Colors.BOLD}{prompt}{Colors.ENDC}").strip()
    except EOFError:
        return ""


def yes(prompt, default=True):
    suffix = " (O/n) : " if default else " (o/N) : "
    ans = ask(prompt + suffix).lower()
    if not ans:
        return default
    return ans in ("o", "oui", "y", "yes", "1")


def ask_language():
    """Demande VF ou VOSTFR/VOST. Renvoie 'vf' ou 'vost'."""
    print(f"\n{Colors.BOLD}{Colors.HEADER}🗣️  LANGUE{Colors.ENDC}")
    print(f"  {Colors.BOLD}1.{Colors.ENDC} VF {Colors.DIM}(français — Movix films & séries, sans clé ; "
          f"zone-téléchargement en plus si clé AllDebrid){Colors.ENDC}")
    print(f"  {Colors.BOLD}2.{Colors.ENDC} VOSTFR / VOST {Colors.DIM}(VO sous-titrée — moviepluto, sous-titres FR + VO){Colors.ENDC}")
    while True:
        pick = ask("Choix (1 = VF, 2 = VOSTFR, Entrée = VF) : ").strip().lower()
        if pick in ("", "1"):
            return "vf"
        if pick == "2":
            return "vost"
        p = _parse_lang(pick)
        if p in ("vf", "vost"):
            return p
        print_status("Choix invalide.", "error")


def parse_selection(text, available):
    """Transforme '1-5', '1,3,5', 'all'… en liste de numéros présents dans
    `available` (liste triée), en gardant l'ordre demandé."""
    text = (text or "").strip().lower()
    valid = set(available)
    if text in ("", "all", "tout", "toutes", "tous", "*"):
        return list(available)
    picked, seen = [], set()
    for tok in re.split(r"[\s,;+/]+", text):
        if not tok:
            continue
        if "-" in tok:
            a, _, b = tok.partition("-")
            if a.isdigit() and b.isdigit():
                for n in range(int(a), int(b) + 1):
                    if n in valid and n not in seen:
                        seen.add(n)
                        picked.append(n)
            continue
        if tok.isdigit():
            n = int(tok)
            if n in valid and n not in seen:
                seen.add(n)
                picked.append(n)
    return picked


# ------------------------------------------------------------ fournisseurs
def build_providers(lang_pref=None):
    """Fournisseurs actifs selon la langue voulue :
      - 'vf' / None : Movix (films & séries, sans clé) + zone-telechargement
        (films, si une clé AllDebrid est configurée) ;
      - 'vost'  : moviepluto (VOSTFR / VOST) ;
      - 'all'   : toutes les sources ensemble."""
    providers = []
    if lang_pref in (None, "vf", "all"):
        # Movix : source VF par défaut, films ET séries, sans débrideur.
        from src.films.movix import Movix
        providers.append(Movix())
        if get_setting("films_alldebrid_apikey"):
            from src.films.zonetelechargement import Zone
            from src.films.alldebrid import AllDebrid
            providers.append(Zone(debrid=AllDebrid()))
    if lang_pref in ("vost", "all"):
        from src.films.moviepluto import MoviePluto
        providers.append(MoviePluto())
    return providers


def _parse_kind(text):
    """'f'/'film'… -> 'movie', 's'/'série'… -> 'tv', sinon None (les deux)."""
    t = (text or "").strip().lower()
    if t in ("f", "film", "films", "movie", "movies", "m"):
        return "movie"
    if t in ("s", "serie", "série", "series", "séries", "tv", "show", "shows"):
        return "tv"
    return None


def _parse_lang(text):
    """'vf'… -> 'vf', 'vost'/'vostfr'… -> 'vost', 'all' -> 'all', sinon None."""
    t = (text or "").strip().lower()
    if t in ("vf", "vff", "vfq", "truefrench", "french", "fr", "1"):
        return "vf"
    if t in ("vost", "vostfr", "vo", "sub", "subbed", "2"):
        return "vost"
    if t in ("all", "tout", "tous", "both", "les deux", "3"):
        return "all"
    return None


# Familles de langues pour classer les lecteurs selon la préférence VF/VOST.
_VF_LANGS = {"VF", "VFF", "VFQ", "TRUEFRENCH", "FRENCH", "MULTI", "FR"}
_VOST_LANGS = {"VOSTFR", "VOST", "VO"}


def _lang_group(lang):
    """'vf' / 'vost' / None pour une langue de Source (ex. 'VOSTFR' -> 'vost')."""
    l = (lang or "").upper()
    if l in _VF_LANGS:
        return "vf"
    if l in _VOST_LANGS:
        return "vost"
    return None


def _determine_lang(args, kind=None):
    """Préférence de langue : --lang, sinon réglage mémorisé, sinon on demande
    (en interactif). None = comportement par défaut (VF) en non-interactif.
    Les séries existent en VF (Movix) comme en VOSTFR (Movix / moviepluto)."""
    if args.lang:
        return _parse_lang(args.lang)
    stored = _parse_lang(get_setting("films_lang") or "")
    if stored:
        return stored
    if sys.stdin.isatty():
        return ask_language()
    return None


def search_all(providers, query, per_source=10, kind=None):
    """Recherche agrégée : au plus `per_source` résultats par fournisseur
    (10 par défaut, soit ~20 au total avec deux sites), regroupés par source
    dans l'ordre des fournisseurs. `kind` ('movie'/'tv') ne garde que ce type."""
    out = []
    for prov in providers:
        try:
            res = prov.search(query, kind=kind) or []
        except Exception as e:
            print_status(f"{prov.label} : recherche impossible ({str(e)[:80]})", "warning")
            continue
        out.extend(res[:per_source])
    return out


def media_from_url(url, providers):
    """Reconnaît une URL collée (Movix .../watch/movie|tv/<id>[/s/e],
    moviepluto .../watch/<slug>/<id>[/s/e] ou zone .../?p=film&id=…) et renvoie
    un média rattaché au bon fournisseur."""
    # Movix : /watch/movie/<id> ou /watch/tv/<id>/<saison>/<épisode>. Testé
    # avant moviepluto (dont la règle /watch/ est plus large).
    mv = next((p for p in providers if getattr(p, "name", None) == "movix"), None)
    if mv and "movix" in url.lower():
        from src.films.movix import parse_watch_url as movix_parse
        parsed = movix_parse(url)
        if parsed:
            mtype, tmdb_id, season, episode = parsed
            m = Media({"id": tmdb_id}, media_type=mtype)
            m.provider = mv
            if season is not None:
                m.pinned_season = season
            if episode is not None:
                m.pinned_episode = episode
            return m
    # moviepluto : /watch/<slug>/<id>[/<saison>/<épisode>]
    mp = next((p for p in providers if getattr(p, "name", None) == "moviepluto"), None)
    if mp and ("moviepluto" in url.lower() or "/watch/" in url.lower()):
        from src.films.moviepluto import parse_watch_url
        parsed_mp = parse_watch_url(url)
        if parsed_mp:
            mtype, tmdb, season, episode = parsed_mp
            # Titre de secours depuis le slug de l'URL (remplacé par le vrai
            # titre TMDB dans details() si une clé TMDB est configurée).
            slug_m = re.search(r"/watch/([^/]+)/\d+", url)
            title = re.sub(r"[-_]+", " ", slug_m.group(1)).strip().title() if slug_m else None
            m = Media({"id": tmdb, "title": title} if title else {"id": tmdb}, media_type=mtype)
            m.provider = mp
            if season is not None:
                m.pinned_season = season
            if episode is not None:
                m.pinned_episode = episode
            return m
    mz = re.search(r'[?&]p=film&id=(\d+)-([a-z0-9\-]+)', url, re.I)
    zone = next((p for p in providers if p.name == "zone"), None)
    if mz and zone:
        m = Media({"id": mz.group(1), "title": re.sub(r"[-_]+", " ", mz.group(2)).title()}, media_type="movie")
        m.provider = zone
        m.url = f"/?p=film&id={mz.group(1)}-{mz.group(2)}"
        return m
    return None


# ---------------------------------------------------------------- recherche
def choose_media(providers, kind=None):
    """Boucle de recherche. `kind` ('movie'/'tv', venant du menu ou de --kind)
    limite les résultats à ce type, sans reposer la question."""
    what = {"movie": "un film", "tv": "une série"}.get(kind, "un film ou une série")
    whats = {"movie": "films", "tv": "séries"}.get(kind, "films & séries")
    while True:
        print(f"{Colors.BOLD}Que voulez-vous faire ?{Colors.ENDC}")
        print(f"  1. Rechercher {what}")
        print(f"  {Colors.DIM}(ou collez une URL d'un des sites — q pour quitter){Colors.ENDC}")
        choice = ask("Choix : ")
        if choice.lower() in ("q", "quit", "exit"):
            return None
        if choice.startswith("http"):
            media = media_from_url(choice, providers)
            if media:
                return media
            print_status("URL non reconnue.", "error")
            continue

        query = choice if choice not in ("1", "") else ask(f"Recherche ({what}) : ")
        if not query:
            continue
        print_status(f"Recherche de « {query} » ({whats}) sur {len(providers)} site(s)...", "loading")
        results = search_all(providers, query, kind=kind)
        if not results:
            print_status("Aucun résultat.", "error")
            continue
        print_results(results)
        while True:
            pick = ask(f"Numéro (1-{len(results)}, Entrée = nouvelle recherche) : ")
            if not pick:
                break
            if pick.isdigit() and 1 <= int(pick) <= len(results):
                return results[int(pick) - 1]
            print_status("Numéro invalide.", "error")


def print_results(results):
    """Affiche les résultats regroupés par source (un en-tête par site), en
    gardant une numérotation globale 1..N pour la sélection."""
    print_separator(title="RÉSULTATS")
    counts = {}
    for m in results:
        p = getattr(m, "provider", None)
        counts[id(p)] = counts.get(id(p), 0) + 1
    last = object()
    for i, m in enumerate(results, 1):
        prov_obj = getattr(m, "provider", None)
        if prov_obj is not last:
            last = prov_obj
            label = getattr(prov_obj, "label", "") or "Source"
            print(f"\n  {Colors.HEADER}{Colors.BOLD}— {label} ({counts.get(id(prov_obj), 0)}) —{Colors.ENDC}")
        tag = f"{Colors.MAGENTA}Série{Colors.ENDC}" if m.is_series else f"{Colors.OKCYAN}Film{Colors.ENDC}"
        y = f" {Colors.DIM}({m.year}){Colors.ENDC}" if m.year else ""
        print(f"  {Colors.BOLD}{i:>2}.{Colors.ENDC} [{tag}] {m.title}{y}")
    print_separator()


def choose_dest(cli_dest):
    if cli_dest:
        return cli_dest
    current = default_dir()
    print(f"\n{Colors.BOLD}{Colors.HEADER}📁 DOSSIER DE DESTINATION{Colors.ENDC}")
    print(f"  {Colors.DIM}Les films iront dans {os.path.join('<dossier>', plex.FILMS_SUBDIR)}, "
          f"les séries dans {os.path.join('<dossier>', plex.SERIES_SUBDIR)}.{Colors.ENDC}")
    while True:
        typed = ask(f"Chemin (Entrée = {current}) : ").strip('"\'')
        path = os.path.expanduser(typed) if typed else current
        problem = folder_problem(path)
        if not problem:
            break
        print_status(problem, "error")
    if typed and os.path.abspath(path) != os.path.abspath(current) and \
            yes("Utiliser ce chemin par défaut les prochaines fois ?", default=False):
        set_setting("films_default_dir", path)
        print_status(f"Chemin par défaut enregistré : {path}", "success")
    return path


# ---------------------------------------------------------------- download
def _no_sources_help(provider, media, season=None, episode=None):
    what = f"S{season:02d}E{episode:02d}" if season else "ce film"
    print_status(f"Aucun lecteur trouvé pour {what}.", "error")
    if getattr(provider, "name", None) == "moviepluto":
        print_status("moviepluto renvoie vers plusieurs lecteurs : certains n'ont pas ce titre, "
                     "ne proposent pas de VOSTFR, ou ne sont pas extractibles.", "info")
        print(f"   {Colors.DIM}1. Ouvrez le titre sur {provider.base} et repérez le serveur (fruit) qui "
              f"joue bien en VOSTFR.{Colors.ENDC}")
        print(f"   {Colors.DIM}2. Figez-le : Réglages → « serveur moviepluto », ou "
              f"--moviepluto-server BLUEBERRY (ou le domaine, ex. vidzee).{Colors.ENDC}")
        return
    print_status(f"Aucun lien de téléchargement exploitable sur cette page ({provider.base}).", "info")


def choose_source(sources, interactive):
    """Propose les lecteurs / qualités disponibles. Renvoie le lecteur choisi,
    ou None = auto (meilleure qualité, les autres en secours). Ne demande rien
    s'il n'y a qu'un seul lecteur (souvent un seul fichier par titre)."""
    if not sources or len(sources) == 1 or not interactive:
        return None
    print(f"\n{Colors.BOLD}{Colors.HEADER}🎥  LECTEURS / QUALITÉS DISPONIBLES{Colors.ENDC}")
    for i, s in enumerate(sources, 1):
        print(f"  {Colors.BOLD}{i}.{Colors.ENDC} {s.describe()}")
    print(f"  {Colors.BOLD}0.{Colors.ENDC} Auto {Colors.DIM}(meilleure qualité, les autres en secours){Colors.ENDC}")
    while True:
        pick = ask("Choix du lecteur (0 = auto) : ").strip()
        if pick in ("", "0"):
            return None
        if pick.isdigit() and 1 <= int(pick) <= len(sources):
            return sources[int(pick) - 1]
        print_status("Choix invalide.", "error")


def _lang_bonus(src):
    """Gros bonus de tri si la langue du lecteur correspond à la préférence
    VF/VOST de la session."""
    if _lang_pref in ("vf", "vost") and _lang_group(src.lang) == _lang_pref:
        return 5000
    return 0


def _ordered_sources(sources, prefer):
    """Lecteurs ordonnés pour l'essai : la langue voulue (VF/VOST) d'abord, puis
    le lecteur préféré (même hébergeur / qualité / langue), sinon par qualité
    décroissante."""
    if not prefer:
        if _lang_pref in ("vf", "vost"):
            return sorted(sources, key=lambda s: _lang_bonus(s) + (s.height or 0), reverse=True)
        return list(sources)  # provider.sources() renvoie déjà meilleure qualité d'abord
    def score(s):
        sc = _lang_bonus(s)
        if s.host == prefer.host:
            sc += 1000
        if prefer.height and s.height == prefer.height:
            sc += 400
        if prefer.lang and s.lang == prefer.lang:
            sc += 200
        return sc + (s.height or 0)
    return sorted(sources, key=score, reverse=True)


# ----------------------------------------------------- téléchargement débridé
_ARCHIVE_RX = re.compile(r"\.(rar|zip|7z|r\d{2}|\d{3}|part\d+\.rar|tar|gz|bz2)$", re.I)


def _is_archive(name):
    return bool(_ARCHIVE_RX.search(name or ""))


def _debrid_out_path(out_path, filename):
    """Garde le nom rangé pour Plex, mais l'extension réelle du fichier débridé
    (souvent .mkv en 4K/BluRay)."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in _VIDEO_EXTS:
        return os.path.splitext(out_path)[0] + ext
    return out_path


def _fetch_simple(url, tmp, headers, size=None):
    """Repli : téléchargement en une seule connexion (hébergeur refusant les
    requêtes par plage)."""
    try:
        with requests.get(url, headers=headers, stream=True, timeout=60) as r:
            r.raise_for_status()
            total = size or int(r.headers.get("Content-Length") or 0)
            bar = tqdm(total=total or None, unit="B", unit_scale=True, unit_divisor=1024,
                       desc="📥 Téléchargement")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=512 * 1024):
                    if chunk:
                        f.write(chunk)
                        bar.update(len(chunk))
            bar.close()
        return True
    except (requests.RequestException, OSError) as e:
        print_status(f"Téléchargement direct échoué : {str(e)[:120]}", "error")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def _fetch_direct(url, out_path, size=None):
    """Télécharge un lien direct (débrideur) : multi-connexions, repli sur une
    connexion simple ; faststart Plex pour les .mp4. True si le fichier est en
    place."""
    tmp = out_path + ".part"
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    label = "📥 " + os.path.basename(out_path)
    if not fast_http.download(url, tmp, headers, SETTINGS["threads"], label=label):
        if not _fetch_simple(url, tmp, headers, size):
            return False
    try:
        os.replace(tmp, out_path)
    except OSError as e:
        print_status(f"Impossible de finaliser le fichier ({e}).", "error")
        return False
    if out_path.lower().endswith(".mp4") and SETTINGS.get("faststart", True):
        ensure_faststart(out_path)
    return True


def _download_via_debrid(provider, src, out_path):
    """Source « téléchargement » (zone + débrideur) : récupère les liens
    dl-protect de la page, débloque le premier qui marche via le débrideur,
    puis télécharge le fichier direct. Renvoie le chemin final (avec l'extension
    réelle) ou None."""
    debrid = getattr(provider, "debrid", None)
    if debrid is None or not getattr(debrid, "configured", False):
        print_status("Aucune clé AllDebrid configurée : impossible de débrider ce lien "
                     "(relance avec --alldebrid-key \"VOTRE_CLÉ\").", "error")
        return None
    links = provider.download_links(getattr(src, "url", None))
    if not links:
        print_status("Aucun lien de téléchargement trouvé sur la page.", "error")
        return None
    last_err = None
    for link in links:
        try:
            direct, filename, size = debrid.resolve(link)
        except Exception as e:
            last_err = str(e)[:160]
            continue
        final = _debrid_out_path(out_path, filename)
        existing = _already_downloaded(final)
        if existing:
            print_status(f"Déjà présent : {existing}", "success")
            return existing
        if _is_archive(filename):
            print_status(f"« {filename} » est une archive (rar/zip…) ; la décompression "
                         "automatique n'est pas encore gérée — je la récupère telle quelle.", "warning")
        gb = f" ({int(size) / 1024 ** 3:.2f} Go)" if size else ""
        print_status(f"Lien débridé : {filename or 'fichier'}{gb}", "success")
        if _fetch_direct(direct, final, size=int(size) if size else None):
            return final
        last_err = "téléchargement du lien direct échoué"
    if last_err:
        print_status(f"Déblocage impossible : {last_err}", "error")
    return None


def _maybe_subtitles(provider, src, out_path, media, season, episode):
    """Récupère les sous-titres FR + VO en sidecar pour une source VOST
    (moviepluto, ou toute source étiquetée VOSTFR/VOST). Best-effort."""
    is_vost = getattr(provider, "name", None) == "moviepluto" or _lang_group(getattr(src, "lang", None)) == "vost"
    if not is_vost:
        return
    try:
        subs.download_for(src, out_path, media=media, season=season, episode=episode)
    except Exception as e:
        print_status(f"Sous-titres : échec ({str(e)[:100]})", "warning")


def _get_resolver(state):
    """Navigateur headless (moviepluto_resolve) créé à la demande et réutilisé
    pour tous les lecteurs d'un même média. Renvoie le résolveur, ou None si
    Playwright est indisponible (dans ce cas on ne redemande plus)."""
    if state.get("resolver") is not None:
        return state["resolver"]
    if state.get("resolve_off"):
        return None
    from src.films import moviepluto_resolve as mpr
    if not mpr.available():
        print_status("Playwright est requis pour extraire ces lecteurs (navigateur).", "error")
        if sys.stdin.isatty() and yes("L'installer maintenant (~1 min, une seule fois) ?", default=True):
            mpr.install(status=print_status)
        if not mpr.available():
            print_status(f"À installer à la main : {mpr.install_hint()}", "info")
            state["resolve_off"] = True
            return None
    resolver = mpr.MoviePlutoResolver(status=print_status, headless=not _browser_visible)
    if not resolver.start():
        state["resolve_off"] = True
        return None
    state["resolver"] = resolver
    return resolver


def _download_resolved_source(resolver, provider, media, src, out_path, season, episode):
    """Ouvre un lecteur JS dans le navigateur, capte son flux .m3u8 (+ sous-
    titres) et le télécharge. True si enregistré."""
    print_status("Ouverture du lecteur dans le navigateur (capture du flux)…", "loading")
    info = resolver.resolve(src.url, getattr(src, "page_referer", None))
    if not info or not info.get("stream"):
        print_status("Aucun flux capté sur ce lecteur, suivant…", "warning")
        return False
    if info.get("subtitles"):
        src.subtitles = info["subtitles"]
    stream = info["stream"]
    ref = info.get("referer") or getattr(src, "page_referer", None)
    # Pour les sous-titres : viser le flux capté (.mpd/.m3u8 embarque souvent
    # les pistes texte) plutôt que la page du lecteur.
    src.resolved_stream = stream
    src.resolved_referer = ref
    print_status(f"Flux capté : {stream[:90]}…", "success")
    if not download_part(stream, out_path, page_url=ref):
        print_status(f"Téléchargement du flux échoué (« {src.describe()} »), lecteur suivant…", "warning")
        return False
    # Beaucoup de flux (moviepluto, movix) sont en HEVC taggé hev1 : on retague
    # en hvc1 (sans ré-encodage) pour que Plex lise image ET son correctement.
    try:
        ensure_hvc1(out_path)
    except Exception:
        pass
    _maybe_subtitles(provider, src, out_path, media, season, episode)
    print_status(f"Enregistré : {out_path}", "success")
    return True


def download_media(provider, media, out_path, season=None, episode=None, prefer=None, sources=None):
    """Télécharge le premier lecteur qui fonctionne (ordonné selon `prefer`).
    Chaque lecteur est traité selon son type : débrideur (zone), navigateur
    (lecteurs JS à résoudre : moviepluto, embeds Movix), ou extraction directe
    (hébergeurs connus). Un seul navigateur sert pour tout le média."""
    existing = _already_downloaded(out_path)
    if existing:
        print_status(f"Déjà présent : {existing}", "success")
        return True
    if sources is None:
        sources = provider.sources(media, season=season, episode=episode)
    if not sources:
        _no_sources_help(provider, media, season, episode)
        return False
    ordered = _ordered_sources(sources, prefer)
    state = {}
    try:
        for i, src in enumerate(ordered, 1):
            print_separator(title=f"LECTEUR {i}/{len(ordered)} · {src.describe()}")
            if getattr(src, "needs_debrid", False):
                final = _download_via_debrid(provider, src, out_path)
                if final:
                    print_status(f"Enregistré : {final}", "success")
                    return True
            elif getattr(src, "needs_resolve", False):
                resolver = _get_resolver(state)
                if resolver is None:
                    continue  # Playwright indisponible : lecteur non résolvable
                if _download_resolved_source(resolver, provider, media, src, out_path, season, episode):
                    return True
                continue  # message déjà affiché par le résolveur
            elif download_part(src.url, out_path, page_url=getattr(src, "page_referer", None) or (provider.base + "/")):
                _maybe_subtitles(provider, src, out_path, media, season, episode)
                print_status(f"Enregistré : {out_path}", "success")
                return True
            print_status(f"Échec sur « {src.describe()} », lecteur suivant…", "warning")
        print_status("Tous les lecteurs ont échoué.", "error")
        return False
    finally:
        resolver = state.get("resolver")
        if resolver:
            resolver.close()


def process_movie(provider, media, dest):
    media, _ = provider.details(media)
    print(f"\n{Colors.BOLD}{Colors.OKGREEN}🎬 {media.title}{Colors.ENDC}"
          + (f"  {Colors.DIM}({media.year}){Colors.ENDC}" if media.year else ""))
    folder, stem = plex.movie_target(dest, media.title, media.year)
    out_path = os.path.join(folder, stem + ".mp4")
    print_status(f"Fichier : {out_path}", "info")
    existing = _already_downloaded(out_path)
    if existing:
        print_status(f"Déjà présent : {existing}", "success")
        return True
    sources = provider.sources(media)
    if not sources:
        _no_sources_help(provider, media)
        clean_temp_files(folder, stem, keep_own=True)
        return False
    prefer = choose_source(sources, sys.stdin.isatty())
    ok = download_media(provider, media, out_path, prefer=prefer, sources=sources)
    clean_temp_files(folder, stem, keep_own=not ok)
    return ok


def _download_single_episode(provider, media, dest, sn, en):
    """Télécharge un seul épisode (saison sn, épisode en) sans passer par la
    liste des saisons/épisodes — utile pour une URL moviepluto qui pointe
    directement un épisode, sans métadonnées TMDB."""
    folder, stem = plex.series_target(dest, media.title, sn, en, media.year, None)
    out_path = os.path.join(folder, stem + ".mp4")
    existing = _already_downloaded(out_path)
    if existing:
        print_status(f"Déjà présent : {existing}", "success")
        return True
    print_separator(title=f"S{sn:02d}E{en:02d}")
    ep_sources = provider.sources(media, season=sn, episode=en)
    if not ep_sources:
        _no_sources_help(provider, media, sn, en)
        clean_temp_files(folder, stem, keep_own=True)
        return False
    prefer = choose_source(ep_sources, sys.stdin.isatty())
    ok = download_media(provider, media, out_path, season=sn, episode=en, prefer=prefer, sources=ep_sources)
    clean_temp_files(folder, stem, keep_own=True)
    return ok


def process_series(provider, media, dest, cli_season=None, cli_episodes=None):
    media, seasons = provider.details(media)
    print(f"\n{Colors.BOLD}{Colors.OKGREEN}📺 {media.title}{Colors.ENDC}"
          + (f"  {Colors.DIM}({media.year}){Colors.ENDC}" if media.year else ""))
    if not seasons:
        # URL moviepluto .../<id>/<saison>/<épisode> : on peut télécharger cet
        # épisode précis sans la liste des saisons (métadonnées indisponibles).
        if getattr(media, "pinned_season", None) and getattr(media, "pinned_episode", None):
            return _download_single_episode(provider, media, dest,
                                            int(media.pinned_season), int(media.pinned_episode))
        print_status("Impossible de lister les saisons. Ajoute une clé TMDB (--tmdb-key) pour "
                     "parcourir saisons/épisodes, ou colle une URL moviepluto avec la saison et "
                     "l'épisode (.../watch/<slug>/<id>/<saison>/<épisode>).", "error")
        return False

    # Choix des saisons
    if cli_season:
        season_numbers = parse_selection(cli_season, [s.number for s in seasons])
    else:
        print_separator(title="SAISONS")
        for s in seasons:
            n = f" — {s.episode_count} épisode(s)" if s.episode_count else ""
            print(f"  {Colors.BOLD}{s.number:>2}.{Colors.ENDC} {s.name or ('Saison ' + str(s.number))}{Colors.DIM}{n}{Colors.ENDC}")
        print_separator()
        season_numbers = parse_selection(
            ask("Saison(s) à télécharger (ex : 1, 1-3, Entrée = toutes) : "), [s.number for s in seasons])
    if not season_numbers:
        print_status("Aucune saison sélectionnée.", "error")
        return False

    failed = 0
    prefer = None          # lecteur préféré, choisi une seule fois
    asked_source = False
    for sn in season_numbers:
        episodes = provider.episodes(media, sn)
        if not episodes:
            print_status(f"Saison {sn} : aucun épisode listé.", "error")
            failed += 1
            continue
        nums = [e.number for e in episodes]
        if cli_episodes:
            chosen = parse_selection(cli_episodes, nums)
        elif len(season_numbers) == 1:
            print_separator(title=f"ÉPISODES — SAISON {sn}")
            for e in episodes:
                t = f" — {e.title}" if e.title else ""
                print(f"  {Colors.BOLD}{e.number:>2}.{Colors.ENDC} Épisode {e.number}{Colors.DIM}{t}{Colors.ENDC}")
            print_separator()
            chosen = parse_selection(
                ask(f"Épisode(s) (1-{nums[-1]}, ex : 1-5, Entrée = tous) : "), nums)
        else:
            chosen = nums  # plusieurs saisons d'un coup : tout
        by_num = {e.number: e for e in episodes}
        for en in chosen:
            ep = by_num[en]
            folder, stem = plex.series_target(dest, media.title, sn, en, media.year, ep.title)
            out_path = os.path.join(folder, stem + ".mp4")
            existing = _already_downloaded(out_path)
            if existing:
                print_status(f"Déjà présent : {existing}", "success")
                continue
            print_separator(title=f"S{sn:02d}E{en:02d}" + (f" · {ep.title}" if ep.title else ""))
            # Choix du lecteur/qualité une seule fois (sur le 1er épisode à
            # télécharger), puis appliqué à tous les suivants.
            ep_sources = None
            if not asked_source:
                ep_sources = provider.sources(media, season=sn, episode=en)
                prefer = choose_source(ep_sources, sys.stdin.isatty())
                asked_source = True
            if not download_media(provider, media, out_path, season=sn, episode=en,
                                  prefer=prefer, sources=ep_sources):
                failed += 1
            clean_temp_files(folder, stem, keep_own=True)

    print_separator(title="RÉSUMÉ")
    if failed:
        print_status(f"Terminé avec {failed} échec(s). Relancez : les épisodes déjà pris sont gardés.", "warning")
    else:
        print_status("Tous les téléchargements sont terminés ! 🎉", "success")
    return failed == 0


def clean_temp_files(folder, stem, keep_own=False):
    if not os.path.isdir(folder) or keep_own:
        return
    for p in temp_files(folder, stem):
        try:
            os.remove(p)
        except OSError:
            pass


def process(provider, media, dest, cli_season=None, cli_episodes=None):
    # Une URL moviepluto .../<id>/<saison>/<épisode> pré-remplit le choix.
    if not cli_season and getattr(media, "pinned_season", None):
        cli_season = str(media.pinned_season)
    if not cli_episodes and getattr(media, "pinned_episode", None):
        cli_episodes = str(media.pinned_episode)
    if media.is_series:
        return process_series(provider, media, dest, cli_season, cli_episodes)
    return process_movie(provider, media, dest)


# -------------------------------------------------------------------- main
def main():
    global _default_dir_override, _lang_pref, _browser_visible
    parser = argparse.ArgumentParser(prog="main.py films",
                                     description="Télécharge des films et séries en .mp4 pour Plex.")
    parser.add_argument("--url", help="URL d'un film / d'une série (ex. https://movix.miami/watch/movie/671 "
                                      "ou https://moviepluto.cc/watch/game-of-thrones/1399/1/1)")
    parser.add_argument("--search", help="Recherche directe par titre")
    parser.add_argument("--kind", choices=["film", "serie", "série", "movie", "tv"],
                        help="Limite la recherche aux films ou aux séries (défaut : les deux)")
    parser.add_argument("--lang", choices=["vf", "vff", "vfq", "vost", "vostfr", "vo", "all"],
                        help="Langue : VF (zone, films seulement) ou VOSTFR/VOST (moviepluto). Défaut : demandé.")
    parser.add_argument("--subtitles", metavar="LANGS",
                        help="Sous-titres VOST en sidecar : 'fr,vo' (défaut), 'fr', 'vo', 'off', "
                             "ou des codes séparés par virgule (ex. fr,en). Mémorisé.")
    parser.add_argument("--sub-fps", metavar="FPS",
                        help="Recale les sous-titres VOST qui dérivent (synchro au début puis "
                             "décalage qui grandit) : indique la fréquence d'origine des sous-titres, "
                             "en général 25 (PAL). Vide = pas de recalage. Mémorisé.")
    parser.add_argument("--moviepluto-server", metavar="SERVEUR",
                        help="Serveur moviepluto à utiliser (nom de fruit ou domaine, ex. BLUEBERRY ou "
                             "vidzee ; mémorisé)")
    parser.add_argument("--moviepluto-site", metavar="URL",
                        help="URL de moviepluto si le domaine change (mémorisée)")
    parser.add_argument("--movix-site", metavar="URL",
                        help="URL de Movix si le domaine change (ex. https://movix.taxi ; mémorisée)")
    parser.add_argument("--tmdb-key", metavar="CLÉ",
                        help="Clé API TMDB (gratuite, themoviedb.org) pour la recherche par titre (Movix, "
                             "moviepluto) (mémorisée, jamais commitée)")
    parser.add_argument("--season", help="Saison(s) pour une série (ex. 1, 1-3, all)")
    parser.add_argument("--episodes", help="Épisode(s) (ex. 1-5, 1,3,5, all)")
    parser.add_argument("--dest", help="Dossier de destination (sinon le chemin par défaut)")
    parser.add_argument("--default-dir", metavar="CHEMIN", help="Chemin par défaut pour cette session (dossier Films du menu)")
    parser.add_argument("--set-default-dir", metavar="CHEMIN", help="Définit le chemin par défaut puis quitte")
    parser.add_argument("--alldebrid-key", metavar="CLÉ",
                        help="Clé API AllDebrid pour débrider zone-telechargement (mémorisée, jamais commitée)")
    parser.add_argument("--zone-site", metavar="URL",
                        help="URL du site zone-telechargement si le domaine change (mémorisée)")
    parser.add_argument("--browser-visible", action="store_true",
                        help="Navigateur visible pour ouvrir les lecteurs moviepluto (nécessite un écran)")
    parser.add_argument("--quality", choices=["480", "720", "1080", "1440", "2160", "best"],
                        help="Qualité max (défaut 1080, mémorisée)")
    parser.add_argument("--threads", type=int, metavar="N", help="Morceaux en parallèle (défaut 32, mémorisé)")
    args = parser.parse_args()

    if args.set_default_dir:
        set_setting("films_default_dir", os.path.expanduser(args.set_default_dir))
        print_status(f"Chemin par défaut : {args.set_default_dir}", "success")
        return
    if args.default_dir:
        _default_dir_override = os.path.expanduser(args.default_dir)
    if args.zone_site:
        set_setting("films_zone_site_url", args.zone_site.rstrip("/"))
    if args.alldebrid_key:
        set_setting("films_alldebrid_apikey", args.alldebrid_key.strip())
        from src.films.alldebrid import AllDebrid, AllDebridError
        try:
            who = AllDebrid().check()
            print_status(f"Clé AllDebrid enregistrée ✅ (compte : {who}).", "success")
        except AllDebridError as e:
            print_status(f"Clé AllDebrid enregistrée, mais la vérification a échoué : {e}", "warning")
    if args.subtitles:
        set_setting("films_subtitles", args.subtitles.strip())
    if args.sub_fps is not None:
        set_setting("films_subtitles_fps", args.sub_fps.strip())
    if args.moviepluto_server:
        set_setting("films_moviepluto_server", args.moviepluto_server.strip())
    if args.moviepluto_site:
        set_setting("films_moviepluto_site_url", args.moviepluto_site.rstrip("/"))
    if args.movix_site:
        set_setting("films_movix_site_url", args.movix_site.rstrip("/"))
    if args.tmdb_key:
        set_setting("films_tmdb_key", args.tmdb_key.strip())
        print_status("Clé TMDB enregistrée ✅ (recherche par titre : Movix, moviepluto).", "success")
    if args.quality:
        set_setting("films_quality", args.quality)
    if args.threads:
        set_setting("films_threads", args.threads)

    quality = str(get_setting("films_quality") or "1080")
    configure(max_height=None if quality == "best" else int(quality),
              threads=get_setting("films_threads") or 32)

    kind = _parse_kind(args.kind)
    banner()
    if kind:
        print(f"  {Colors.DIM}Filtre : {'films' if kind == 'movie' else 'séries'} uniquement{Colors.ENDC}")

    _browser_visible = args.browser_visible
    # Choix de la langue (VF / VOSTFR), demandé une fois pour la session.
    _lang_pref = _determine_lang(args, kind)
    if _lang_pref == "vost":
        srv = get_setting("films_moviepluto_server")
        subs_label = subs.subtitles_setting()
        reche = "TMDB (clé)" if get_setting("films_tmdb_key") else "URL collée (pas de clé TMDB)"
        print(f"  {Colors.DIM}Langue : VOSTFR / VOST (moviepluto) · recherche : {reche}{Colors.ENDC}")
        print(f"  {Colors.DIM}Serveur moviepluto : {srv or 'vidnest (défaut)'} · "
              f"sous-titres : {'aucun' if not subs.subtitles_enabled() else subs_label}{Colors.ENDC}")
    elif _lang_pref == "all":
        print(f"  {Colors.DIM}Langue : VF + VOSTFR (toutes sources){Colors.ENDC}")
    elif _lang_pref == "vf":
        has_zone = bool(get_setting("films_alldebrid_apikey"))
        extra = " + zone-téléchargement (films)" if has_zone else ""
        print(f"  {Colors.DIM}Langue : VF (Movix films & séries{extra}){Colors.ENDC}")

    print(f"  {Colors.DIM}Chemin par défaut : {default_dir()}{Colors.ENDC}")
    quality_label = f"{SETTINGS['max_height']}p max" if SETTINGS["max_height"] else "la meilleure"
    print(f"  {Colors.DIM}Qualité : {quality_label} · {SETTINGS['threads']} téléchargements en parallèle{Colors.ENDC}")
    ffmpeg_hint()
    print()

    if not get_setting("films_tmdb_key"):
        pasted = ("une URL Movix (.../watch/movie|tv/<id>[/<saison>/<épisode>])" if _lang_pref != "vost"
                  else "une URL moviepluto (.../watch/<slug>/<id>[/<saison>/<épisode>])")
        print_status("Recherche par titre indisponible (pas de clé TMDB). "
                     f"Colle {pasted}, ou ajoute une clé TMDB gratuite : --tmdb-key \"TA_CLÉ\" "
                     "(themoviedb.org → Paramètres → API).", "info")

    providers = build_providers(_lang_pref)
    if not providers:
        print_status("Aucune source active pour cette langue.", "error")
        return
    print_status("Sources actives : " + ", ".join(p.label for p in providers) + ".", "info")
    print()

    # Mode direct (ligne de commande)
    media = None
    if args.url:
        media = media_from_url(args.url, providers)
        if media is None:
            print_status("URL non reconnue (Movix .../watch/movie|tv/<id>[/s/e], "
                         "moviepluto .../watch/<slug>/<id>[/s/e] ou zone .../?p=film&id=…), "
                         "ou le fournisseur correspondant n'est pas actif pour cette langue.", "error")
            return
    elif args.search:
        results = search_all(providers, args.search, kind=kind)
        if not results:
            print_status("Aucun résultat.", "error")
            return
        print_results(results)
        pick = ask(f"Numéro (1-{len(results)}) : ")
        if not (pick.isdigit() and 1 <= int(pick) <= len(results)):
            return
        media = results[int(pick) - 1]

    if media is not None:
        process(media.provider, media, choose_dest(args.dest), args.season, args.episodes)
        return

    # Mode interactif
    while True:
        media = choose_media(providers, kind=kind)
        if media is None:
            break
        process(media.provider, media, choose_dest(args.dest), args.season, args.episodes)
        if not yes("\nTélécharger autre chose ?", default=False):
            break
        print()


def run(argv=None):
    """Point d'entrée utilisé par le lanceur ; argv sans le nom du programme."""
    if argv is not None:
        sys.argv = [sys.argv[0]] + list(argv)
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Colors.WARNING}Interrompu. Relancez le même média pour reprendre là où ça s'est arrêté.{Colors.ENDC}",
              flush=True)
        sys.stderr.flush()
        os._exit(130)
    except Exception:
        import traceback
        traceback.print_exc()
        print(f"\n{Colors.FAIL}Erreur inattendue : copiez le message ci-dessus pour la signaler.{Colors.ENDC}", flush=True)
        sys.exit(1)
