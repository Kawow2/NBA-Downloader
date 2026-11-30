"""Purge : libérer de la place dans les bibliothèques Plex.

    python main.py purge                 écran de purge à la souris : Films, Séries, Anime, NBA
    python main.py purge --nba           supprime les matchs NBA téléchargés il y a plus de 3 mois
    python main.py purge --nba --days 30 --dry-run    ce qui serait supprimé, sans rien supprimer

La purge NBA est aussi faite automatiquement une fois par semaine par
nba-watch, avec un mail listant les matchs supprimés (réglage
« nba_purge_days », 90 jours par défaut, 0 = jamais).
"""
import argparse
import os
import sys

from src.var import Colors, print_status
from src.utils.config.config import get_setting
from src.purge import library as lib

DEFAULT_NBA_DAYS = 90


def days_label(days):
    """90 -> « 3 mois », 15 -> « 15 jours »."""
    if days >= 30 and days % 30 == 0:
        return f"{days // 30} mois"
    return f"{days} jour" + ("s" if days > 1 else "")


def nba_purge_days():
    """Nombre de jours avant suppression d'un match NBA (0 = jamais)."""
    value = get_setting("nba_purge_days", DEFAULT_NBA_DAYS)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return DEFAULT_NBA_DAYS


def purge_nba(root, days, dry_run=False, ask=False):
    """Supprime les matchs téléchargés il y a plus de `days` jours (vidéo,
    parties, miniature) et les fichiers temporaires de plus de 2 jours.
    Retourne {"games": [(nom, taille, date du fichier)] supprimés,
    "freed": octets libérés, "errors": [...]}."""
    result = {"games": [], "freed": 0, "errors": []}
    if not root or not os.path.isdir(root):
        msg = f"dossier NBA introuvable ({root or 'aucun dossier NBA réglé'})"
        print_status(f"Purge NBA : {msg}.", "warning")
        result["errors"].append(msg)
        return result
    games = lib.old_nba_games(root, days)
    temps = lib.temp_files([root], older_than_days=2)
    if not games and not temps:
        print_status(f"Purge NBA : aucun match téléchargé il y a plus de {days_label(days)}.", "info")
        return result
    total = sum(g.size for g in games) + sum(lib.measure(p)[0] for p in temps)
    print_status(f"Purge NBA : {len(games)} match(s) téléchargé(s) il y a plus de {days_label(days)}"
                 + (f", {len(temps)} fichier(s) temporaire(s)" if temps else "")
                 + f" — {lib.human_size(total)}", "info")
    for g in games:
        print(f"   {Colors.DIM}- {g.label} ({lib.human_size(g.size)}, {lib.human_age(g.mtime)}){Colors.ENDC}")
    for p in temps:
        print(f"   {Colors.DIM}- {os.path.basename(p)} (temporaire){Colors.ENDC}")
    if dry_run:
        print_status("SIMULATION : rien n'a été supprimé.", "info")
        return result
    if ask:
        try:
            answer = input(f"{Colors.BOLD}Supprimer définitivement ? (o/N) : {Colors.ENDC}").strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("o", "oui", "y", "yes"):
            print_status("Rien n'a été supprimé.", "info")
            return result
    # Match par match : la liste (et le mail de nba-watch) ne contient que
    # ce qui a vraiment été supprimé.
    for g in games:
        freed, errors = lib.delete_paths(g.paths, [root])
        result["freed"] += freed
        result["errors"] += errors
        if not errors:
            result["games"].append((g.label, g.size, g.mtime))
    freed, errors = lib.delete_paths(temps, [root])
    result["freed"] += freed
    result["errors"] += errors
    for e in result["errors"]:
        print_status(f"Pas supprimé : {e}", "warning")
    print_status(f"Purge NBA : {len(result['games'])} match(s) supprimé(s), "
                 f"{lib.human_size(result['freed'])} libérés.", "success")
    return result


def _tabs(folders):
    from src.purge.tui import Tab
    from src.films.plex import SERIES_SUBDIR
    tabs = []
    films = folders.get("films")
    if films and os.path.isdir(films):
        if os.path.isdir(os.path.join(films, "Films")):
            tabs.append(Tab("Films", "films", os.path.join(films, "Films"), lib.scan_films))
        if os.path.isdir(os.path.join(films, SERIES_SUBDIR)):
            tabs.append(Tab("Séries", "shows", os.path.join(films, SERIES_SUBDIR), lib.scan_shows))
    anime = folders.get("anime")
    if anime and os.path.isdir(anime):
        tabs.append(Tab("Anime", "shows", anime, lib.scan_shows))
    nba = folders.get("nba")
    if nba and os.path.isdir(nba):
        tabs.append(Tab("NBA", "nba", nba, lib.scan_nba))
    return tabs


def interactive(folders):
    """Écran de purge (curses). folders : {"films": ..., "anime": ..., "nba": ...}."""
    try:
        import curses  # noqa: F401
    except ImportError:
        print_status("L'écran de purge a besoin du module curses.", "error")
        if os.name == "nt":
            print(f"   Installez-le : \"{sys.executable}\" -m pip install windows-curses")
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print_status("L'écran de purge doit être lancé dans un terminal (pour NBA en automatique : purge --nba --yes).",
                     "error")
        return 1
    tabs = _tabs(folders)
    if not tabs:
        print_status("Aucune bibliothèque trouvée : réglez les dossiers dans Réglages.", "error")
        return 1
    from src.purge import tui
    tui.run(tabs, nba_days=nba_purge_days() or DEFAULT_NBA_DAYS)
    return 0


def run(argv, folders):
    parser = argparse.ArgumentParser(
        prog="main.py purge",
        description="Libère de la place : écran à la souris (Films, Séries, Anime, NBA), "
                    "ou suppression automatique des vieux matchs NBA (--nba).")
    parser.add_argument("--nba", action="store_true",
                        help="Supprime sans écran les matchs NBA téléchargés il y a plus de --days jours")
    parser.add_argument("--days", type=int, default=None,
                        help=f"Avec --nba : âge en jours (défaut : réglage, {DEFAULT_NBA_DAYS})")
    parser.add_argument("--dry-run", action="store_true", help="Avec --nba : montre sans rien supprimer")
    parser.add_argument("-y", "--yes", action="store_true", help="Avec --nba : ne pas demander de confirmation")
    args = parser.parse_args(argv)
    if args.nba:
        days = args.days if args.days is not None else (nba_purge_days() or DEFAULT_NBA_DAYS)
        if days < 1:
            print_status("--days doit valoir au moins 1.", "error")
            return 1
        purge_nba(folders.get("nba"), days, dry_run=args.dry_run,
                  ask=not args.yes and sys.stdin.isatty())
        return 0
    return interactive(folders)
