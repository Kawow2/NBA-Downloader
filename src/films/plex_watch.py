"""plex-watch : télécharge automatiquement les nouveautés de la watchlist Plex.

Un passage (lancé toutes les heures par le timer systemd / cron installé par
install-watch.sh) :

  1. lit la **watchlist** du compte Plex (token de compte) → liste d'id TMDB
     + type (film / série) ;
  2. la compare à la mémoire (`plex-watch-state.json`) : ne garde que les
     **nouveautés** ;
  3. télécharge chaque nouveauté via **Movix** en **VF**, à la **meilleure
     qualité disponible** (plafond de qualité levé) :
       - film  : le film ;
       - série : **tous les épisodes disponibles** sur Movix, une seule fois ;
  4. mémorise, puis **mail** « <titre> téléchargé » (réglage mail **partagé**
     avec nba-watch : `nba-watch --setup-mail`).

Au **tout premier passage**, la watchlist actuelle est seulement **mémorisée**
(rien n'est téléchargé) : seuls les ajouts suivants sont pris. Pour télécharger
la watchlist actuelle tout de suite : `plex-watch --catch-up`.

    python main.py plex-watch                    un passage
    python main.py plex-watch --dry-run          montre ce qui serait fait, sans rien télécharger
    python main.py plex-watch --plex-token "TOKEN"   enregistre le token du compte Plex
    python main.py plex-watch --catch-up         télécharge aussi la watchlist actuelle (pas que les ajouts)
    python main.py plex-watch --list             watchlist vue + mémoire
    python main.py plex-watch --setup-mail       règle l'envoi des mails (partagé avec nba-watch)
    python main.py plex-watch --test-mail        envoie un mail de test

Token Plex : ouvre un film/série sur ton serveur Plex dans un navigateur →
menu ⋮ → « Obtenir les informations » / « Get Info » → « Afficher le XML / View
XML » ; le `X-Plex-Token=...` est dans l'URL de la page XML. (Voir aussi
support.plex.tv « Finding an authentication token ».)
"""
import argparse
import json
import os
import sys
import traceback
from datetime import datetime, timedelta

import requests

from src.var import Colors, print_status, print_separator
from src.utils.config.config import get_setting
from src.utils.check.check_folder import folder_problem
from src.films import plex as plexnames
# Réutilise l'envoi de mail et le format de log de nba-watch (réglage mail
# partagé) ; l'état/les alertes de plex-watch ont leurs propres fichiers.
from src.nba import watch as nw

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "plex-watch.json")
STATE_PATH = os.path.join(ROOT, "plex-watch-state.json")
LOCK_PATH = os.path.join(ROOT, ".plex-watch.lock")
LOG_PATH = os.path.join(ROOT, "logs", "plex-watch.log")
LOG_MAX_SIZE = 10 * 1024 ** 2
LOG_KEEP = 2 * 1024 ** 2
_DRY_RUN = False

# La watchlist a migré de metadata.provider.plex.tv (désormais 404) vers
# discover.provider.plex.tv ; on essaie discover d'abord, l'ancien hôte en repli.
PLEX_WATCHLIST_HOSTS = ["https://discover.provider.plex.tv", "https://metadata.provider.plex.tv"]
PLEX_WATCHLIST_PATH = "/library/sections/watchlist/all"
PLEX_METADATA_URL = "https://metadata.provider.plex.tv/library/metadata/"

DEFAULT_CONFIG = {
    "plex_token": "",
    # Vide = dossier Films & Séries réglé dans le programme.
    "dest": "",
    # Abandon d'un titre après ce nombre de passages en échec (mail d'alerte).
    "max_fail": 4,
    "alert_every_hours": 12,
}


# ------------------------------------------------------------------ config/état
def _write_json(path, data, private=False):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg.update(json.load(f) or {})
        except (OSError, json.JSONDecodeError):
            print_status(f"{CONFIG_PATH} illisible : réglages par défaut.", "warning")
    return cfg


def save_config(cfg):
    _write_json(CONFIG_PATH, cfg, private=True)  # contient le token Plex


def load_state():
    state = {}
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, json.JSONDecodeError):
            print_status(f"{STATE_PATH} illisible : repart de zéro.", "warning")
    state.setdefault("items", {})
    state.setdefault("alerts", {})
    state.setdefault("initialized", False)
    return state


def save_state(state):
    _write_json(STATE_PATH, state)


def _now():
    return datetime.now().replace(microsecond=0)


# ------------------------------------------------------------------ mail (partagé)
def _mail_cfg():
    """Config mail partagée avec nba-watch (nba-watch.json → email)."""
    nw_cfg = nw.load_config(nw.CONFIG_PATH)
    return {"email": nw_cfg.get("email") or {}, "alert_every_hours": 12}


def send_mail(subject, body):
    nw._DRY_RUN = _DRY_RUN
    return nw.send_mail(_mail_cfg(), subject, body)


def alert(state, key, subject, body):
    """Mail de problème, renvoyé pour la même cause seulement après
    alert_every_hours."""
    last = state["alerts"].get(key)
    every = timedelta(hours=12)
    if last:
        try:
            if _now() - datetime.fromisoformat(last) < every:
                print_status(f"Alerte « {subject} » déjà envoyée le {last} : pas de nouveau mail.", "info")
                return
        except ValueError:
            pass
    if send_mail(subject, body):
        state["alerts"][key] = _now().isoformat()
        save_state(state)


def clear_alert(state, key):
    if state["alerts"].pop(key, None):
        save_state(state)


# ------------------------------------------------------------------ log
_LogStream = nw._LogStream


def _trim_log():
    try:
        if os.path.getsize(LOG_PATH) <= LOG_MAX_SIZE:
            return
        with open(LOG_PATH, "rb+") as f:
            f.seek(-LOG_KEEP, os.SEEK_END)
            tail = f.read()
            f.seek(0)
            f.truncate()
            f.write(b"[... log raccourci ...]\n" + tail[tail.find(b"\n") + 1:])
    except OSError:
        pass


def _lock():
    import fcntl
    f = open(LOCK_PATH, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


# ------------------------------------------------------------------ watchlist Plex
class PlexError(Exception):
    pass


def _plex_headers(token):
    return {
        "Accept": "application/json",
        "X-Plex-Token": token,
        "X-Plex-Client-Identifier": "nba-downloader-plex-watch",
        "X-Plex-Product": "NBA-Downloader",
        "X-Plex-Version": "1.0",
    }


def _tmdb_from_guids(guids):
    for g in guids or []:
        gid = (g.get("id") if isinstance(g, dict) else "") or ""
        if gid.startswith("tmdb://"):
            return gid[len("tmdb://"):].split("?")[0].strip() or None
    return None


def _fetch_detail_guids(rating_key, token):
    """Récupère les Guid d'un titre si la liste ne les contient pas."""
    if not rating_key:
        return []
    try:
        r = requests.get(PLEX_METADATA_URL + str(rating_key),
                         headers=_plex_headers(token),
                         params={"includeGuids": 1}, timeout=25)
        if r.status_code >= 400:
            return []
        meta = ((r.json() or {}).get("MediaContainer") or {}).get("Metadata") or []
        return (meta[0].get("Guid") if meta else []) or []
    except (requests.RequestException, ValueError):
        return []


def _watchlist_get(url, token, start, size):
    """Une page de watchlist. Repli sans X-Plex-Container-Size si Plex le
    rejette (HTTP 400 « Invalid value provided for x-plex-container-size »)."""
    base = {"X-Plex-Container-Start": start, "includeGuids": 1}
    r = requests.get(url, headers=_plex_headers(token),
                     params={**base, "X-Plex-Container-Size": size}, timeout=30)
    if r.status_code == 400:
        r = requests.get(url, headers=_plex_headers(token), params=base, timeout=30)
    return r


def _fetch_watchlist_host(url, token):
    out, start, size = [], 0, 50
    while True:
        try:
            r = _watchlist_get(url, token, start, size)
        except requests.RequestException as e:
            raise PlexError(f"Plex injoignable : {str(e)[:120]}")
        if r.status_code == 401:
            raise PlexError("token Plex refusé (401) : vérifie-le (plex-watch --plex-token)")
        if r.status_code >= 400:
            raise PlexError(f"HTTP {r.status_code} sur {url}")
        try:
            mc = (r.json() or {}).get("MediaContainer") or {}
        except ValueError:
            raise PlexError(f"réponse Plex illisible (pas du JSON) sur {url}")
        meta = mc.get("Metadata") or []
        for m in meta:
            ptype = (m.get("type") or "").lower()
            mtype = "movie" if ptype == "movie" else "tv" if ptype == "show" else None
            if not mtype:
                continue
            tmdb = _tmdb_from_guids(m.get("Guid"))
            if not tmdb:
                tmdb = _tmdb_from_guids(_fetch_detail_guids(m.get("ratingKey"), token))
            out.append({"type": mtype, "tmdb": tmdb,
                        "title": m.get("title") or "?",
                        "year": m.get("year"),
                        "rating_key": m.get("ratingKey")})
        got = len(meta)
        total = int(mc.get("totalSize") or mc.get("size") or got or 0)
        start += got
        if not got or start >= total:
            break
    return out


def fetch_watchlist(token):
    """Liste de la watchlist Plex : [{type: 'movie'/'tv', tmdb, title, year}].
    Essaie discover.provider.plex.tv, puis l'ancien hôte. Lève PlexError."""
    if not token:
        raise PlexError("aucun token Plex (plex-watch --plex-token \"TOKEN\")")
    last = None
    for host in PLEX_WATCHLIST_HOSTS:
        try:
            return _fetch_watchlist_host(host + PLEX_WATCHLIST_PATH, token)
        except PlexError as e:
            last = e
            # 404 = mauvais hôte : on tente le suivant. Toute autre erreur
            # (401, réseau…) vient du bon hôte : inutile d'insister.
            if "HTTP 404" not in str(e):
                raise
    raise last


def item_key(it):
    return f"{it['type']}:{it['tmdb']}"


# ------------------------------------------------------------------ téléchargement
def _prepare_download(threads):
    """Prépare le pipeline films pour un téléchargement VF, meilleure qualité."""
    from src.nba.downloader import configure
    from src.films import app as films_app
    configure(max_height=None, threads=threads)  # None = meilleure qualité dispo
    films_app._lang_pref = "vf"
    films_app._browser_visible = False
    return films_app


def _download_movie(films_app, movix, it, dest):
    from src.films.media import Media
    media = Media({"id": it["tmdb"]}, media_type="movie")
    folder, stem = plexnames.movie_target(dest, it["title"], it.get("year"))
    out_path = os.path.join(folder, stem + ".mp4")
    ok = films_app.download_media(movix, media, out_path)
    films_app.clean_temp_files(folder, stem, keep_own=not ok)
    return ok


def _download_series(films_app, movix, it, dest, rec):
    """Télécharge tous les épisodes disponibles pas encore pris. Renvoie
    (tout_fini, nb_nouveaux, nb_echecs)."""
    from src.films.media import Media
    media = Media({"id": it["tmdb"]}, media_type="tv")
    episodes = movix.available_episodes(media)
    if not episodes:
        return False, 0, 0
    done = set(rec.get("episodes_done") or [])
    new, failed = 0, 0
    for sn, en in episodes:
        tag = f"S{sn:02d}E{en:02d}"
        if tag in done:
            continue
        folder, stem = plexnames.series_target(dest, it["title"], sn, en, it.get("year"))
        out_path = os.path.join(folder, stem + ".mp4")
        print_separator(title=f"{it['title']} · {tag}")
        if films_app.download_media(movix, media, out_path, season=sn, episode=en):
            done.add(tag)
            new += 1
        else:
            failed += 1
        films_app.clean_temp_files(folder, stem, keep_own=True)
    rec["episodes_done"] = sorted(done)
    all_done = len(done) >= len(episodes)
    return all_done, new, failed


# ------------------------------------------------------------------ un passage
def run_pass(cfg, state, dest, dry_run=False, catch_up=False):
    try:
        watchlist = fetch_watchlist(cfg.get("plex_token"))
    except PlexError as e:
        print_status(f"Watchlist Plex : {e}", "error")
        if not dry_run:
            alert(state, "plex", "Plex-Downloader : watchlist inaccessible",
                  f"Impossible de lire la watchlist Plex : {e}\n\n"
                  "Vérifie le token (plex-watch --plex-token \"TOKEN\").")
        return 1
    clear_alert(state, "plex")
    print_status(f"Watchlist Plex : {len(watchlist)} titre(s).", "info")

    # Premier passage (jamais rien traité) : on mémorise la watchlist actuelle
    # comme base, sans rien télécharger, sauf --catch-up. Si des titres sont
    # déjà en mémoire (un --catch-up a déjà tourné), on ne re-mémorise pas :
    # on enchaîne sur le téléchargement incrémental (et on reprend les échecs).
    if not state.get("initialized") and not catch_up and not state.get("items"):
        for it in watchlist:
            if it["tmdb"]:
                state["items"].setdefault(item_key(it),
                                          {"title": it["title"], "type": it["type"], "done": True,
                                           "baseline": True, "saved_at": _now().isoformat()})
        state["initialized"] = True
        if not dry_run:
            save_state(state)
        print_status(f"{len(watchlist)} titre(s) mémorisé(s) comme base : les prochains ajouts "
                     "seront téléchargés. Pour récupérer la watchlist actuelle maintenant : "
                     "plex-watch --catch-up.", "success")
        return 0

    # À partir d'ici (passage normal après la base, ou --catch-up) on est
    # initialisé : les passages suivants ne doivent plus re-mémoriser la base
    # (sinon un titre en échec serait marqué « fait » sans jamais être repris).
    if not state.get("initialized"):
        state["initialized"] = True
        if not dry_run:
            save_state(state)

    # Nouveautés à traiter.
    todo = []
    for it in watchlist:
        if not it["tmdb"]:
            print_status(f"« {it['title']} » : pas d'id TMDB dans Plex, ignoré.", "warning")
            continue
        rec = state["items"].get(item_key(it))
        if rec and rec.get("done"):
            continue
        todo.append(it)
    if not todo:
        print_status("Rien de nouveau dans la watchlist.", "success")
        return 0

    films_app = movix = None
    max_fail = int(cfg.get("max_fail") or 4)
    for it in todo:
        key = item_key(it)
        rec = state["items"].setdefault(key, {"title": it["title"], "type": it["type"],
                                              "attempts": 0, "episodes_done": []})
        rec["title"], rec["type"] = it["title"], it["type"]
        label = f"{it['title']}" + (f" ({it['year']})" if it.get("year") else "")
        kind = "série" if it["type"] == "tv" else "film"
        if dry_run:
            print_status(f"SIMULATION : {kind} « {label} » serait téléchargé (TMDB {it['tmdb']}).", "info")
            continue
        if films_app is None:
            films_app = _prepare_download(int(get_setting("films_threads") or 32))
            from src.films.movix import Movix
            movix = Movix()

        print_separator(title=f"{kind.upper()} · {label}")
        try:
            if it["type"] == "movie":
                ok = _download_movie(films_app, movix, it, dest)
                all_done, new, failed = (ok, 1 if ok else 0, 0 if ok else 1)
            else:
                all_done, new, failed = _download_series(films_app, movix, it, dest, rec)
        except Exception:
            tb = traceback.format_exc()
            print(tb, flush=True)
            all_done, new, failed = False, 0, 1

        if all_done:
            rec["done"] = True
            rec["saved_at"] = _now().isoformat()
            rec.pop("attempts", None)
            state["items"][key] = rec
            save_state(state)
            n = f" ({len(rec.get('episodes_done') or [])} épisode(s))" if it["type"] == "tv" else ""
            print_status(f"« {label} » téléchargé{n}.", "success")
            send_mail(f"{label} téléchargé{n}",
                      f"Nouveau {kind} de ta watchlist Plex téléchargé : {label}{n}.\n")
            clear_alert(state, key)
        else:
            rec["attempts"] = int(rec.get("attempts") or 0) + 1
            state["items"][key] = rec
            save_state(state)
            if new:
                print_status(f"« {label} » : {new} épisode(s) pris, {failed} en échec — on reprendra.", "warning")
            if rec["attempts"] >= max_fail:
                rec["done"] = True  # abandon : on ne réessaie plus
                save_state(state)
                alert(state, key, f"Plex-Downloader : échec « {label} »",
                      f"Le {kind} « {label} » (TMDB {it['tmdb']}) n'a pas pu être téléchargé "
                      f"après {rec['attempts']} passages (aucun lecteur exploitable sur Movix).\n")
            else:
                print_status(f"« {label} » : échec, nouvel essai au prochain passage "
                             f"({rec['attempts']}/{max_fail}).", "warning")
    return 0


# ------------------------------------------------------------------ CLI auxiliaires
def show_list(cfg, state):
    print_separator(title="WATCHLIST PLEX")
    token = cfg.get("plex_token")
    if not token:
        print("  (aucun token Plex : plex-watch --plex-token \"TOKEN\")")
    else:
        try:
            wl = fetch_watchlist(token)
            for it in wl:
                rec = state["items"].get(item_key(it)) if it["tmdb"] else None
                st = "✓ fait" if rec and rec.get("done") else ("en cours" if rec else "nouveau")
                tmdb = it["tmdb"] or "sans id TMDB"
                print(f"  [{'série' if it['type'] == 'tv' else 'film'}] {it['title']} — {st} ({tmdb})")
        except PlexError as e:
            print(f"  Watchlist inaccessible : {e}")
    e = (nw.load_config(nw.CONFIG_PATH).get("email") or {})
    print(f"\n  Mails : {'vers ' + str(e.get('to')) + ' via ' + str(e.get('smtp_host')) if e.get('to') else 'pas réglés (plex-watch --setup-mail)'}")
    print(f"  Configuration : {CONFIG_PATH if os.path.exists(CONFIG_PATH) else '(pas encore créée)'}")


# ------------------------------------------------------------------ main
def main(argv, default_dir=None):
    parser = argparse.ArgumentParser(prog="main.py plex-watch",
                                     description="Télécharge les nouveautés de la watchlist Plex "
                                                 "(à lancer toutes les heures : install-watch.sh).")
    parser.add_argument("--dry-run", action="store_true", help="Montre ce qui serait fait, sans rien télécharger ni mémoriser")
    parser.add_argument("--plex-token", metavar="TOKEN", help="Enregistre le token du compte Plex (jamais commité)")
    parser.add_argument("--catch-up", action="store_true", help="Télécharge aussi la watchlist actuelle (pas seulement les ajouts)")
    parser.add_argument("--list", action="store_true", help="Watchlist vue par Plex + état mémorisé")
    parser.add_argument("--setup-mail", action="store_true", help="Règle l'envoi des mails (partagé avec nba-watch)")
    parser.add_argument("--test-mail", action="store_true", help="Envoie un mail de test")
    parser.add_argument("--dest", help="Dossier Films & Séries (sinon \"dest\" de la config, sinon le dossier films)")
    parser.add_argument("--default-dir", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    global _DRY_RUN
    _DRY_RUN = args.dry_run
    cfg = load_config()
    state = load_state()

    if args.plex_token:
        cfg["plex_token"] = args.plex_token.strip()
        save_config(cfg)
        print_status("Token Plex enregistré ✅ (plex-watch.json, jamais commité).", "success")
        return 0
    if args.setup_mail:
        nw_cfg = nw.load_config(nw.CONFIG_PATH)
        nw.setup_mail(nw_cfg, nw.CONFIG_PATH)  # réglage mail partagé avec nba-watch
        return 0
    if args.test_mail:
        return 0 if send_mail("Plex-Downloader Test", "Mail de test de plex-watch : l'envoi fonctionne.\n") else 1
    if args.list:
        show_list(cfg, state)
        return 0

    # ----- un passage (timer / cron)
    if not sys.stdout.isatty() and not isinstance(sys.stdout, _LogStream):
        _trim_log()
        sys.stdout = _LogStream(sys.stdout)
        sys.stderr = _LogStream(sys.stderr)
    lock = _lock()
    if lock is None:
        print_status("Le passage précédent est encore en cours : rien à faire.", "info")
        return 0
    dest = os.path.expanduser(args.dest or cfg.get("dest") or args.default_dir or default_dir
                              or get_setting("films_default_dir") or "")
    print_separator(title=f"PLEX-WATCH · {_now().strftime('%d/%m/%Y %H:%M')}")
    if not dest:
        print_status("Aucun dossier Films & Séries : mets \"dest\" dans plex-watch.json "
                     "ou python main.py --set-films-dir DOSSIER.", "error")
        return 1
    problem = folder_problem(dest)
    if problem:
        print_status(f"Dossier inaccessible : {problem}", "error")
        if not args.dry_run:
            alert(state, "folder", "Plex-Downloader : dossier inaccessible", f"{dest} : {problem}\n")
        return 1
    clear_alert(state, "folder")
    try:
        return run_pass(cfg, state, dest, dry_run=args.dry_run, catch_up=args.catch_up)
    except Exception:
        tb = traceback.format_exc()
        print(tb, flush=True)
        if not args.dry_run:
            alert(state, "crash", "Plex-Downloader : erreur inattendue",
                  f"Le passage automatique a planté :\n\n{tb}\nLog : {LOG_PATH}")
        return 1
    finally:
        lock.close()


def run(argv=None, default_dir=None):
    """Point d'entrée utilisé par le lanceur ; argv sans le nom du programme."""
    try:
        code = main(list(argv or []), default_dir=default_dir)
    except KeyboardInterrupt:
        print("\nInterrompu.", flush=True)
        code = 130
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code or 0)
