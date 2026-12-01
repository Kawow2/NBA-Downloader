"""nba-watch : surveillance automatique des matchs NBA.

Un passage (lancé toutes les heures pile de 8 h à 23 h par le timer systemd
installé par install-watch.sh, ou par cron) :

  1. pour chaque équipe suivie, cherche son dernier match sur le site ;
  2. le compare au dernier match mémorisé pour cette équipe
     (nba-watch-state.json) : même match -> rien à faire ;
  3. match différent -> téléchargement automatique (1er serveur, toutes les
     parties, rien sous 1 Go), puis mail « nouveau match <équipe> téléchargé ».
     Un match entre deux équipes suivies n'est téléchargé qu'une fois, avec
     un seul mail pour les deux.
  4. une fois le match du jour d'une équipe trouvé, elle n'est plus cherchée
     avant le lendemain.

Une fois par semaine, les matchs téléchargés il y a plus de 3 mois sont
supprimés, avec un mail qui les liste (réglage « nba_purge_days », 0 =
jamais ; voir src/purge/app.py). À chaque passage, mail d'alerte (une fois
par jour au plus) si un disque des bibliothèques a moins de
« disk_alert_free_gb » Go libres (50 par défaut, 0 = jamais).

Une équipe ajoutée est d'abord seulement mémorisée (son match actuel n'est
pas téléchargé) : seuls les matchs suivants le sont. Un téléchargement raté
est retenté au passage suivant ; mail d'alerte après plusieurs échecs, si
Cloudflare bloque le site, si le site ou le dossier est inaccessible, ou en
cas d'erreur inattendue.

    python main.py nba-watch                    un passage
    python main.py nba-watch --dry-run          montre ce qui serait fait, sans rien télécharger
    python main.py nba-watch --add Knicks Lakers / --remove Lakers / --list
    python main.py nba-watch --setup-mail       réglage de l'envoi des mails
    python main.py nba-watch --test-mail        envoie un mail de test
    python main.py nba-watch --redownload Knicks   le prochain passage retélécharge le dernier match
"""
import argparse
import getpass
import json
import os
import re
import smtplib
import ssl
import sys
import traceback
from datetime import datetime, date, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from src.var import Colors, print_status, print_separator
from src.utils.config.config import get_setting
from src.utils.check.check_folder import folder_problem
from src.nba.site import Site, normalize_text

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "nba-watch.json")
STATE_PATH = os.path.join(ROOT, "nba-watch-state.json")
LOCK_PATH = os.path.join(ROOT, ".nba-watch.lock")
LOG_PATH = os.path.join(ROOT, "logs", "nba-watch.log")
LOG_MAX_SIZE = 10 * 1024 ** 2   # beyond this, the log keeps only its end
LOG_KEEP = 2 * 1024 ** 2
_DRY_RUN = False  # --dry-run: mails shown, not sent

DEFAULT_CONFIG = {
    "teams": [],
    # Vide = le dossier NBA réglé dans le programme (Réglages / --set-nba-dir).
    "dest": "",
    # Mail d'alerte quand un nouveau match n'a pas pu être téléchargé
    # après ce nombre de passages (1 passage = 1 heure)...
    "failure_alert_after": 3,
    # ... et abandon de ce match après ce nombre de passages (mail aussi).
    "max_attempts": 24,
    # Une même alerte (Cloudflare, site ou dossier inaccessible, erreur)
    # n'est renvoyée qu'après ce nombre d'heures.
    "alert_every_hours": 12,
    # Mail quand un disque des bibliothèques (NBA, Anime, Films & Séries) a
    # moins que ce nombre de Go libres (0 = jamais). Une fois par jour au plus.
    "disk_alert_free_gb": 50,
    "email": {
        "to": "",
        "from": "",
        "smtp_host": "mail.infomaniak.com",
        "smtp_port": 587,
        "user": "",
        "password": "",
    },
}


# ---------------------------------------------------------------- files
def _write_json(path, data, private=False):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def load_config(path):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        email = {**cfg["email"], **(user.get("email") or {})}
        cfg.update(user)
        cfg["email"] = email
    return cfg


def save_config(path, cfg):
    _write_json(path, cfg, private=True)  # contains the mail password


def load_state():
    state = {}
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, json.JSONDecodeError):
            print_status(f"{STATE_PATH} illisible : repart de zéro (les équipes seront re-mémorisées).", "warning")
    for k in ("teams", "pending", "alerts"):
        state.setdefault(k, {})
    return state


def save_state(state):
    _write_json(STATE_PATH, state)


def team_key(team):
    return normalize_text(team)


def _now():
    return datetime.now().replace(microsecond=0)


# ---------------------------------------------------------------- output
_ANSI = re.compile(r"\033\[[0-9;]*m")


class _LogStream:
    """Without a terminal (timer, cron -> log file): every line starts
    with the date and time, colours are dropped."""

    def __init__(self, stream):
        self.stream = stream
        self.line_start = True

    def write(self, text):
        text = _ANSI.sub("", text)
        out = []
        for piece in re.split(r"(\n)", text):
            if not piece:
                continue
            if self.line_start and piece != "\n":
                out.append(_now().strftime("[%Y-%m-%d %H:%M:%S] "))
            out.append(piece)
            self.line_start = piece == "\n"
        self.stream.write("".join(out))
        self.stream.flush()
        return len(text)

    def flush(self):
        self.stream.flush()

    def isatty(self):
        return False

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _trim_log():
    """The log file is opened in append mode by systemd: cut it to its end
    when it gets big (the next writes still go to the new end)."""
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


# ---------------------------------------------------------------- mail
_LINK = re.compile(r"https?://([^/\s:]+)[^\s]*", re.IGNORECASE)


def _without_links(text):
    """Links -> site name only (« basketball-video »). A link to a replay
    site is on the anti-spam blocklists: with it, the mail goes to spam or
    is silently dropped (the test mail, without link, arrived)."""
    def name(m):
        host = m.group(1).lower()
        if host.startswith("www."):
            host = host[4:]
        return f"le site {host.rsplit('.', 1)[0]}"
    return _LINK.sub(name, text)


def send_mail(cfg, subject, body):
    if _DRY_RUN:
        print_status(f"SIMULATION : mail « {subject} » pas envoyé.", "info")
        return False
    e = cfg.get("email") or {}
    to = e.get("to") or []
    if isinstance(to, str):
        to = [a.strip() for a in to.split(",") if a.strip()]
    host = e.get("smtp_host")
    if not to or not host:
        print_status(f"Mail non envoyé (envoi pas réglé : python main.py nba-watch --setup-mail) : {subject}", "warning")
        return False
    sender = e.get("from") or e.get("user") or to[0]
    msg = EmailMessage()
    msg["Subject"] = _without_links(subject)
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    # Without Date / Message-ID, the anti-spam filters mark the mail down.
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    msg.set_content(_without_links(body))
    port = int(e.get("smtp_port") or 587)
    try:
        context = ssl.create_default_context()
        if port == 465:
            smtp = smtplib.SMTP_SSL(host, port, timeout=30, context=context)
        else:
            smtp = smtplib.SMTP(host, port, timeout=30)
            smtp.starttls(context=context)
        with smtp:
            if e.get("user"):
                smtp.login(e["user"], e.get("password") or "")
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        print_status(f"Mail « {subject} » refusé : identifiant ou mot de passe incorrect pour {e.get('user')} "
                     "(il faut le mot de passe d'appareil / d'application / jeton SMTP, pas celui du compte). "
                     "./start.sh --no-tmux nba-watch --setup-mail", "error")
        return False
    except (smtplib.SMTPException, OSError) as ex:
        print_status(f"Échec de l'envoi du mail « {subject} » : {ex}", "error")
        return False
    print_status(f"Mail envoyé à {', '.join(to)} : {subject}", "success")
    return True


def alert(cfg, state, key, subject, body, every_hours=None):
    """Problem mail, sent again for the same problem only after
    alert_every_hours (the watch runs every hour). body may be a function,
    only called when the mail is really sent."""
    last = state["alerts"].get(key)
    every = timedelta(hours=float(every_hours or cfg.get("alert_every_hours") or 12))
    if last:
        try:
            if _now() - datetime.fromisoformat(last) < every:
                print_status(f"Alerte « {subject} » déjà envoyée le {last} : pas de nouveau mail.", "info")
                return
        except ValueError:
            pass
    if callable(body):
        body = body()
    if send_mail(cfg, subject, body):
        state["alerts"][key] = _now().isoformat()
        save_state(state)


def clear_alert(state, key):
    if state["alerts"].pop(key, None):
        save_state(state)


def _teams_label(teams):
    teams = list(teams)
    return teams[0] if len(teams) == 1 else ", ".join(teams[:-1]) + " et " + teams[-1]


# ---------------------------------------------------------------- one pass
def _record(team, game, path=None, found=False):
    return {
        "team": team,
        "url": game.url,
        "title": game.title,
        "date": game.date.isoformat() if game.date else None,
        "saved_at": _now().isoformat(),
        "path": path,
        # Day a new game was found (downloaded): the team is not searched
        # again until the next day.
        "found_on": _now().date().isoformat() if found else None,
    }


def _found_today(state, team):
    known = state["teams"].get(team_key(team)) or {}
    return known.get("found_on") == _now().date().isoformat()


def _older_than_known(game, known):
    """The site's latest game for the team is older than the one already
    remembered (newest one removed or re-posted?): not a new game."""
    if not (game.date and known.get("date")):
        return False
    try:
        return game.date < date.fromisoformat(known["date"])
    except ValueError:
        return False


def _new_game_body(title, when, files):
    return f"{title} ({when})\n\nFichier :\n{files}\n\nÀ regarder dans Plex, bibliothèque Sports.\n"


def _cloudflare_alert(cfg, state, site):
    alert(cfg, state, "cloudflare", "NBA-Downloader : Cloudflare bloque le site",
          f"{site.base} demande une vérification Cloudflare : aucun match ne peut être vérifié ni téléchargé.\n\n"
          "À faire : lancer le programme à la main une fois (./start.sh puis NBA), il demandera le cookie "
          "cf_clearance et le User-Agent de votre navigateur. Les passages automatiques reprendront ensuite.")


def run_pass(cfg, state, dest, dry_run=False):
    from src.nba.app import find_latest_game, process_game, apply_settings
    teams = [t for t in cfg.get("teams") or [] if str(t).strip()]
    if not teams:
        print_status("Aucune équipe suivie : python main.py nba-watch --add \"Knicks\"", "error")
        return 1
    done_today = [t for t in teams if _found_today(state, t)]
    if done_today:
        print_status(f"Match du jour déjà trouvé pour {_teams_label(done_today)} : plus de recherche avant demain.", "info")
    teams = [t for t in teams if t not in done_today]
    if not teams:
        print_status("Toutes les équipes ont leur match du jour : rien à faire jusqu'à demain.", "success")
        return 0
    apply_settings()
    site = Site(interactive=False)
    print_status(f"Équipes suivies : {', '.join(teams)} · dossier : {dest}" + (" · SIMULATION (--dry-run)" if dry_run else ""), "info")

    # The site itself first: down or behind Cloudflare -> one alert, no
    # per-team noise.
    if next(site.iter_latest_games(), None) is None:
        if site.cloudflare_blocked:
            _cloudflare_alert(cfg, state, site)
        else:
            alert(cfg, state, "site", "NBA-Downloader : site inaccessible",
                  f"{site.base} n'a pas répondu ou n'affiche aucun match (dernier état : {site.last_status}).\n"
                  "Si ça dure, le domaine a peut-être changé : python main.py nba --site <nouvelle URL>.")
        return 1
    clear_alert(state, "cloudflare")
    clear_alert(state, "site")

    new_games = {}        # url -> {"game": Game, "teams": [...]}
    all_found = True
    for team in teams:
        print_separator(title=team.upper())
        key = team_key(team)
        game = find_latest_game(site, team)
        if site.cloudflare_blocked:
            _cloudflare_alert(cfg, state, site)
            return 1
        if not game:
            all_found = False
            continue
        known = state["teams"].get(key)
        if not known:
            print_status(f"Première vérification de « {team} » : ce match est mémorisé, pas téléchargé. "
                         "Les prochains matchs le seront.", "info")
            if not dry_run:
                state["teams"][key] = _record(team, game)
                save_state(state)
            continue
        if known.get("url") == game.url:
            print_status(f"Pas de nouveau match pour « {team} » (dernier : {known.get('title')}).", "info")
            continue
        if _older_than_known(game, known):
            print_status(f"« {game.title} » est plus ancien que le dernier match mémorisé ({known.get('title')}) : ignoré.", "info")
            continue
        print_status(f"Nouveau match pour « {team} » : {game.title}", "success")
        new_games.setdefault(game.url, {"game": game, "teams": []})["teams"].append(team)

    if all_found and not dry_run:
        # Pending games no team points to any more (a newer game came out).
        stale = [u for u in state["pending"] if u not in new_games]
        for u in stale:
            del state["pending"][u]
        if stale:
            save_state(state)

    if not new_games:
        return 0
    problem = folder_problem(dest)
    if problem:
        print_status(problem, "error")
        alert(cfg, state, "dest", "NBA-Downloader : dossier de téléchargement inaccessible",
              f"Nouveau(x) match(s) trouvé(s) mais le dossier {dest} est inutilisable :\n{problem}\n\n"
              "(Disque externe pas monté ?) Le téléchargement sera retenté au prochain passage.")
        return 1
    clear_alert(state, "dest")

    rc = 0
    for url, item in new_games.items():
        game, game_teams = item["game"], item["teams"]
        label = _teams_label(game_teams)
        print_separator(title=f"NOUVEAU MATCH : {label}")
        pending = state["pending"].get(url) or {"title": game.title, "teams": [], "first_seen": _now().isoformat(),
                                                "attempts": 0, "alerted": False, "gave_up": False}
        pending["teams"] = sorted(set(pending["teams"]) | set(game_teams))
        if pending.get("gave_up"):
            print_status(f"« {game.title} » : abandonné après {pending['attempts']} essais "
                         f"(--redownload {game_teams[0]!r} pour réessayer).", "info")
            continue
        if dry_run:
            print_status(f"SIMULATION : « {game.title} » serait téléchargé, puis mail "
                         f"« nouveau match {label} téléchargé ».", "info")
            continue

        result = process_game(site, url, dest, listed=game, auto=True) or {"status": "failed", "reason": "?"}
        if site.cloudflare_blocked:
            _cloudflare_alert(cfg, state, site)  # not the game's fault: no attempt counted
            return 1
        status = result.get("status")
        if status in ("downloaded", "present"):
            path = (result.get("paths") or [None])[0]
            for team in game_teams:
                state["teams"][team_key(team)] = _record(team, game, path, found=True)
            state["pending"].pop(url, None)
            save_state(state)
            if status == "present":
                print_status(f"« {game.title} » était déjà dans le dossier : mémorisé, pas de mail.", "info")
                continue
            files = "\n".join(f"  {p}" for p in result.get("paths") or [])
            when = game.date.strftime("%d/%m/%Y") if game.date else "date inconnue"
            send_mail(cfg, f"nouveau match {label} téléchargé", _new_game_body(game.title, when, files))
            continue

        rc = 1
        pending["attempts"] += 1
        pending["last_error"] = result.get("reason")
        pending["last_try"] = _now().isoformat()
        attempts = pending["attempts"]
        max_attempts = int(cfg.get("max_attempts") or 24)
        print_status(f"Échec ({attempts}/{max_attempts}) : {pending['last_error']}. Nouvel essai au prochain passage.", "error")
        if attempts >= max_attempts:
            pending["gave_up"] = True
            send_mail(cfg, f"NBA-Downloader : match {label} abandonné",
                      f"{game.title}\n{url}\n\nToujours impossible à télécharger après {attempts} essais "
                      f"(depuis le {pending['first_seen']}).\nDernière erreur : {pending['last_error']}\n\n"
                      f"Plus aucun essai pour ce match. Pour réessayer : python main.py nba-watch --redownload \"{game_teams[0]}\"\n")
        elif attempts >= int(cfg.get("failure_alert_after") or 3) and not pending.get("alerted"):
            pending["alerted"] = True
            send_mail(cfg, f"NBA-Downloader : échec du téléchargement du match {label}",
                      f"{game.title}\n{url}\n\nNouveau match trouvé mais pas téléchargé après {attempts} essais.\n"
                      f"Dernière erreur : {pending['last_error']}\n\n"
                      f"Le programme réessaie toutes les heures (jusqu'à {max_attempts} essais).\n")
        state["pending"][url] = pending
        save_state(state)
    return rc


PURGE_EVERY_DAYS = 7


def _next_purge(state):
    """Date of the next weekly purge (None: at the next pass)."""
    try:
        return date.fromisoformat(state.get("last_purge") or "") + timedelta(days=PURGE_EVERY_DAYS)
    except ValueError:
        return None


def weekly_purge(cfg, state, dest, dry_run=False):
    """Once a week: delete the games downloaded more than nba_purge_days
    days ago (src/purge), then mail the list. Never blocks the downloads."""
    from src.purge.app import nba_purge_days, purge_nba, days_label
    from src.purge.library import human_size, disk_usage
    days = nba_purge_days()
    due = _next_purge(state)
    if not days or (due and date.today() < due):
        return
    print_status(f"Purge hebdomadaire : matchs téléchargés il y a plus de {days_label(days)}.", "loading")
    try:
        result = purge_nba(dest, days, dry_run=dry_run)
    except Exception as e:
        print_status(f"Purge des vieux matchs impossible : {e}", "warning")
        result = {"games": [], "freed": 0, "errors": [str(e)]}
    if result["games"] or result["errors"]:
        n = len(result["games"])
        lines = [f"- {name} ({human_size(size)}, téléchargé le {datetime.fromtimestamp(mtime):%d/%m/%Y})"
                 for name, size, mtime in sorted(result["games"])]
        body = (f"{n} match(s) téléchargé(s) il y a plus de {days_label(days)} supprimé(s), "
                f"{human_size(result['freed'])} libérés.\n\n" + "\n".join(lines) + "\n")
        if result["errors"]:
            body += "\nPas supprimé :\n" + "\n".join(f"- {e}" for e in result["errors"]) + "\n"
        for path, total, used, free in disk_usage([dest]):
            body += f"\nEspace libre : {human_size(free)} sur {human_size(total)} ({path}).\n"
        body += (f"\nProchaine purge dans {PURGE_EVERY_DAYS} jours. Durée réglable : Réglages → 17 "
                 f"(0 = jamais).\n")
        subject = (f"NBA : {n} vieux match{'s' if n > 1 else ''} supprimé{'s' if n > 1 else ''} "
                   f"({human_size(result['freed'])} libérés)" if n else "NBA : purge des vieux matchs incomplète")
        send_mail(cfg, subject, body)
    if not dry_run:
        state["last_purge"] = date.today().isoformat()
        save_state(state)


def library_dirs(dest):
    """Folders of the Plex libraries: NBA (dest) + Anime + Films & Séries."""
    dirs = [dest] + [get_setting(f"{c}_default_dir") for c in ("anime", "films")]
    return [os.path.expanduser(d) for d in dirs if d and os.path.isdir(os.path.expanduser(d))]


def check_disk(cfg, state, dest):
    """Mail (once a day at most) when a library's disk is almost full, with
    what takes the most space."""
    from src.purge.library import human_size, disk_usage
    try:
        limit_gb = float(cfg.get("disk_alert_free_gb") or 0)
    except (TypeError, ValueError):
        limit_gb = 0
    if limit_gb <= 0:
        return
    for path, total, used, free in disk_usage(library_dirs(dest)):
        key = f"disk:{path}"
        if free >= limit_gb * 1024 ** 3:
            clear_alert(state, key)
            continue
        print_status(f"Disque presque plein : {human_size(free)} libres sur {human_size(total)} ({path}).", "warning")
        alert(cfg, state, key, f"Serveur Plex : disque presque plein ({human_size(free)} libres)",
              lambda path=path, total=total, free=free: _disk_body(dest, path, total, free, limit_gb),
              every_hours=24)


def _disk_body(dest, path, total, free, limit_gb):
    """Mail text: free space and the biggest items of the libraries on that disk."""
    from src.purge import library as lib
    from src.films.plex import SERIES_SUBDIR
    dev = os.stat(path).st_dev
    sources = []
    for d in library_dirs(dest):
        if os.stat(d).st_dev != dev:
            continue
        if d == dest:
            sources += [("NBA", item) for item in lib.scan_nba(d)]
        elif d == os.path.expanduser(get_setting("anime_default_dir") or ""):
            sources += [("Anime", item) for item in lib.scan_shows(d)]
        else:
            sources += [("Films", item) for item in lib.scan_films(os.path.join(d, "Films"))]
            sources += [("Séries", item) for item in lib.scan_shows(os.path.join(d, SERIES_SUBDIR))]
    biggest = sorted(sources, key=lambda s: -s[1].size)[:15]
    body = (f"Il reste {lib.human_size(free)} libres sur {lib.human_size(total)} sur le disque de {path} "
            f"(alerte sous {limit_gb:g} Go).\n\n")
    if biggest:
        body += "Ce qui prend le plus de place :\n" + "\n".join(
            f"- {kind} › {item.label} : {lib.human_size(item.size)}" + (
                f" (téléchargé {lib.human_age(item.mtime)})" if item.mtime else "")
            for kind, item in biggest) + "\n\n"
    body += ("Pour faire de la place : ./start.sh purge (écran à la souris : cocher des films, saisons, "
             "matchs, puis Supprimer).\nCe mail est renvoyé au plus une fois par jour tant que le disque reste "
             "presque plein (seuil : disk_alert_free_gb dans nba-watch.json, 0 = jamais).\n")
    return body


# ---------------------------------------------------------------- commands
# Mail providers offered by --setup-mail: (name, SMTP host, port, help).
MAIL_PROVIDERS = [
    ("Infomaniak (Suisse, gratuit : adresse @ik.me / @etik.com / @ikmail.com)", "mail.infomaniak.com", 587,
     "Compte gratuit « my kSuite » sur infomaniak.com. Puis, dans my kSuite : ⋮ à côté de l'adresse → "
     "paramètres de l'adresse → « Gérer le mot de passe » → créer un mot de passe d'appareil (affiché une "
     "seule fois) : c'est lui qu'il faut donner ici, pas le mot de passe du compte."),
    ("Proton Mail (Suisse, payant + adresse sur votre propre domaine)", "smtp.protonmail.ch", 587,
     "Proton ne permet l'envoi SMTP qu'avec une offre payante ET une adresse sur votre domaine (pas @proton.me "
     "ni @pm.me). Settings → IMAP/SMTP → SMTP tokens → créer un jeton : c'est le mot de passe à donner ici."),
    ("Gmail", "smtp.gmail.com", 587,
     "Validation en 2 étapes activée, puis myaccount.google.com/apppasswords → mot de passe d'application "
     "(16 lettres) : c'est lui qu'il faut donner ici."),
    ("Autre (Posteo, mailbox.org, OVH, votre FAI…)", "", 587,
     "Serveur SMTP, port et identifiants indiqués par votre fournisseur."),
]


def setup_mail(cfg, path):
    e = cfg["email"]

    def ask(label, current, secret=False):
        shown = ("*" * 8 if current else "") if secret else current
        prompt = f"{Colors.BOLD}{label}{f' [{shown}]' if shown else ''} : {Colors.ENDC}"
        value = getpass.getpass(prompt) if secret else input(prompt)
        return value.strip() or current

    print_separator(title="ENVOI DES MAILS")
    print("  Fournisseur de l'adresse d'envoi (une adresse dédiée au serveur, conseillé) :")
    for i, (name, *_rest) in enumerate(MAIL_PROVIDERS, 1):
        print(f"   {i}. {name}")
    current = next((i for i, p in enumerate(MAIL_PROVIDERS, 1) if p[1] and p[1] == e.get("smtp_host")), 1)
    choice = ask("Choix", str(current))
    _name, host, port, help_text = MAIL_PROVIDERS[int(choice) - 1 if choice.isdigit() and 1 <= int(choice) <= len(MAIL_PROVIDERS) else 0]
    print_status(help_text, "info")
    if not host:
        host = ask("Serveur SMTP (ex. smtp.exemple.com)", e.get("smtp_host") or "")
        port = int(ask("Port SMTP (587 = STARTTLS, 465 = SSL)", str(e.get("smtp_port") or 587)))
    e["smtp_host"], e["smtp_port"] = host, port
    e["user"] = ask("Adresse d'envoi (identifiant SMTP)", e.get("user") or "")
    password = ask("Mot de passe (d'appareil / d'application / jeton SMTP)", e.get("password") or "", secret=True)
    e["password"] = password.replace(" ", "") if host == "smtp.gmail.com" else password
    e["to"] = ask("Adresse qui reçoit les mails", e.get("to") if isinstance(e.get("to"), str) else ", ".join(e.get("to") or []))
    e["from"] = e.get("from") or ""
    save_config(path, cfg)
    print_status(f"Enregistré dans {path} (serveur {host}:{port}). Test : ./start.sh --no-tmux nba-watch --test-mail", "success")


def show_list(cfg, state):
    teams = cfg.get("teams") or []
    print_separator(title="ÉQUIPES SUIVIES")
    if not teams:
        print("  (aucune)")
    for t in teams:
        known = state["teams"].get(team_key(t))
        if _found_today(state, t):
            print(f"  {Colors.BOLD}{t}{Colors.ENDC} : match du jour trouvé ({known.get('title')}) : plus de recherche avant demain")
            continue
        last = f"{known.get('title')} (mémorisé le {known.get('saved_at')})" if known and known.get("url") else \
            "rien de mémorisé : le prochain passage mémorise son dernier match" if not known else \
            "le prochain passage retélécharge son dernier match"
        print(f"  {Colors.BOLD}{t}{Colors.ENDC} : {last}")
    for url, p in state["pending"].items():
        status = "abandonné" if p.get("gave_up") else f"{p.get('attempts')} essai(s)"
        print(f"  {Colors.WARNING}en attente{Colors.ENDC} : {p.get('title')} ({status}, dernière erreur : {p.get('last_error')})")
    from src.purge.app import nba_purge_days, days_label
    days = nba_purge_days()
    due = _next_purge(state)
    print(f"\n  Purge des vieux matchs : " + (
        f"après {days_label(days)}, chaque semaine (dernière : {state.get('last_purge') or 'jamais'}, "
        f"prochaine : {due.strftime('%d/%m/%Y') if due else 'au prochain passage'})" if days else "désactivée"))
    limit = cfg.get("disk_alert_free_gb") or 0
    print(f"  Alerte disque : {'sous ' + str(limit) + ' Go libres' if limit else 'désactivée'}")
    e = cfg.get("email") or {}
    print(f"\n  Mails : {'vers ' + str(e.get('to')) + ' via ' + str(e.get('smtp_host')) if e.get('to') else 'pas réglés (--setup-mail)'}")
    print(f"  Configuration : {CONFIG_PATH if os.path.exists(CONFIG_PATH) else '(pas encore créée)'}")


def _lock():
    import fcntl
    f = open(LOCK_PATH, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main(argv, default_dir=None):
    parser = argparse.ArgumentParser(prog="main.py nba-watch",
                                     description="Télécharge automatiquement les nouveaux matchs des équipes suivies "
                                                 "(à lancer toutes les heures : install-watch.sh).")
    parser.add_argument("--dry-run", action="store_true", help="Montre ce qui serait fait, sans rien télécharger ni mémoriser")
    parser.add_argument("--add", nargs="+", metavar="ÉQUIPE", help="Ajoute des équipes suivies")
    parser.add_argument("--remove", nargs="+", metavar="ÉQUIPE", help="Retire des équipes suivies")
    parser.add_argument("--list", action="store_true", help="Équipes suivies et derniers matchs mémorisés")
    parser.add_argument("--redownload", nargs="+", metavar="ÉQUIPE",
                        help="Oublie le dernier match mémorisé : le prochain passage le (re)télécharge")
    parser.add_argument("--setup-mail", action="store_true", help="Règle l'envoi des mails (adresse, mot de passe)")
    parser.add_argument("--test-mail", action="store_true", help="Envoie un mail de test")
    parser.add_argument("--dest", help="Dossier de destination (sinon \"dest\" de la configuration, sinon le dossier NBA)")
    parser.add_argument("--config", default=CONFIG_PATH, help=f"Fichier de configuration (défaut {CONFIG_PATH})")
    parser.add_argument("--default-dir", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    global _DRY_RUN
    _DRY_RUN = args.dry_run
    cfg = load_config(args.config)
    state = load_state()

    if args.add or args.remove:
        teams = list(cfg.get("teams") or [])
        for t in args.add or []:
            if team_key(t) not in map(team_key, teams):
                teams.append(t.strip())
                print_status(f"Ajoutée : {t} (son match actuel sera mémorisé au prochain passage, sans téléchargement)", "success")
        for t in args.remove or []:
            before = len(teams)
            teams = [x for x in teams if team_key(x) != team_key(t)]
            state["teams"].pop(team_key(t), None)
            print_status(f"Retirée : {t}" if len(teams) < before else f"« {t} » n'était pas suivie", "info")
        cfg["teams"] = teams
        save_config(args.config, cfg)
        save_state(state)
        show_list(cfg, state)
        return 0
    if args.redownload:
        for t in args.redownload:
            key = team_key(t)
            known = state["teams"].get(key)
            if not known:
                print_status(f"Rien de mémorisé pour « {t} ».", "warning")
                continue
            for url, p in list(state["pending"].items()):
                if key in map(team_key, p.get("teams", [])) or url == known.get("url"):
                    del state["pending"][url]
            known["url"], known["date"], known["found_on"] = None, None, None
            print_status(f"« {t} » : le prochain passage téléchargera son dernier match.", "success")
        save_state(state)
        return 0
    if args.list:
        show_list(cfg, state)
        return 0
    if args.setup_mail:
        setup_mail(cfg, args.config)
        return 0
    if args.test_mail:
        # Same form as a real « nouveau match » mail, so that a mail the
        # filters would refuse is refused here too.
        dest = os.path.expanduser(cfg.get("dest") or args.default_dir or default_dir
                                  or get_setting("nba_default_dir") or "")
        example = os.path.join(dest, f"Season {date.today().year}",
                               f"NBA - {date.today().isoformat()} - Test vs Test.mp4")
        ok = send_mail(cfg, "nouveau match Test téléchargé",
                       "(Mail de test de nba-watch, même forme qu'un vrai mail de nouveau match.)\n\n"
                       + _new_game_body("Test vs Test", date.today().strftime("%d/%m/%Y"), f"  {example}"))
        return 0 if ok else 1

    # ----- one pass (timer / cron)
    if not sys.stdout.isatty() and not isinstance(sys.stdout, _LogStream):
        _trim_log()
        sys.stdout = _LogStream(sys.stdout)
        sys.stderr = _LogStream(sys.stderr)
    lock = _lock()
    if lock is None:
        print_status("Le passage précédent est encore en cours (téléchargement long) : rien à faire.", "info")
        return 0
    dest = os.path.expanduser(args.dest or cfg.get("dest") or args.default_dir or default_dir
                              or get_setting("nba_default_dir") or "")
    print_separator(title=f"NBA-WATCH · {_now().strftime('%d/%m/%Y %H:%M')}")
    if not dest:
        print_status("Aucun dossier NBA : mettez \"dest\" dans nba-watch.json ou python main.py --set-nba-dir DOSSIER", "error")
        return 1
    try:
        weekly_purge(cfg, state, dest, dry_run=args.dry_run)
        try:
            check_disk(cfg, state, dest)
        except Exception as e:
            print_status(f"Vérification de l'espace disque impossible : {e}", "warning")
        return run_pass(cfg, state, dest, dry_run=args.dry_run)
    except Exception:
        tb = traceback.format_exc()
        print(tb, flush=True)
        if not args.dry_run:
            alert(cfg, state, "crash", "NBA-Downloader : erreur inattendue",
                  f"Le passage automatique a planté :\n\n{tb}\nLog : {LOG_PATH}")
        return 1
    finally:
        lock.close()


def run(argv=None, default_dir=None):
    """Entry point used by the launcher; argv excludes the program name."""
    try:
        code = main(list(argv or []), default_dir=default_dir)
    except KeyboardInterrupt:
        print("\nInterrompu.", flush=True)
        code = 130
    sys.stdout.flush()
    sys.stderr.flush()
    # yt-dlp worker threads may still be alive: leave at once.
    os._exit(code or 0)
