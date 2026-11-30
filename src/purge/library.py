"""Lecture des bibliothèques (Films, Séries, Anime, NBA) et suppression.

Chaque bibliothèque devient une liste d'« éléments » :

    Films  : un élément par film (son dossier « Titre (Année) »)
    Séries : un élément par série, avec un sous-élément par saison
    Anime  : idem (« Season 01 », « Specials », anciens dossiers « saison1 »...)
    NBA    : un élément par saison (« Season 2026 »), avec un sous-élément par
             match (ses parties pt1/pt2, sa miniature .jpg et ses fichiers
             temporaires compris)

Rien n'est jamais supprimé en dehors du dossier de la bibliothèque, ni le
dossier de la bibliothèque lui-même.
"""
import os
import re
import shutil
import time

VIDEO_EXT = (".mp4", ".mkv", ".m4v", ".avi", ".ts", ".mov", ".webm")
DAY = 24 * 3600

# Fichiers temporaires laissés par un téléchargement interrompu (mêmes motifs
# que src/nba/downloader.py, plus ceux de la conversion anime et du faststart).
TEMP_FILE = re.compile(
    r"(\.part(-Frag\d+(\.part)?)?|\.ytdl|\.mp4\.txt|\.thumb-tmp\.jpg|\.faststart\.part|\.hvc1\.part)$"
    r"|\.ytdlp\.", re.IGNORECASE)
_PART = re.compile(r" - pt\d+$", re.IGNORECASE)
_PART_REST = re.compile(r" - pt\d+(\.|$)", re.IGNORECASE)


class Item:
    """Un film, une série, une saison ou un match.

    paths    : ce qui est supprimé pour cet élément (dossiers ou fichiers)
    children : saisons d'une série, matchs d'une saison NBA
    whole    : quand tous les sous-éléments sont choisis, supprimer le dossier
               entier (séries : affiches, .match... compris). Sinon (saisons
               NBA), seuls les sous-éléments sont supprimés, puis le dossier
               s'il est vide.
    """

    def __init__(self, label, paths, size=0, videos=0, mtime=0.0, children=None, whole=True):
        self.label = label
        self.paths = list(paths)
        self.size = size
        self.videos = videos
        self.mtime = mtime
        self.children = children or []
        self.whole = whole

    @property
    def leaves(self):
        return self.children or [self]

    def __repr__(self):
        return f"Item({self.label!r}, {human_size(self.size)}, {len(self.children)} enfants)"


# ---------------------------------------------------------------- utilities
def human_size(n):
    n = float(n or 0)
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024:
            return (f"{n:.0f} {unit}" if unit in ("o", "Ko", "Mo") or n >= 100 else f"{n:.1f} {unit}").replace(".", ",")
        n /= 1024
    return f"{n:.2f} To".replace(".", ",")


def human_age(mtime, now=None):
    if not mtime:
        return ""
    days = int(((now or time.time()) - mtime) // DAY)
    if days <= 0:
        return "aujourd'hui"
    if days == 1:
        return "hier"
    if days < 60:
        return f"il y a {days} j"
    if days < 730:
        return f"il y a {days // 30} mois"
    return f"il y a {days // 365} ans"


def natural_key(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]


def is_video(name):
    return name.lower().endswith(VIDEO_EXT) and not TEMP_FILE.search(name)


def _hidden(name):
    return name.startswith(".") or name.lower() in ("@eadir", "lost+found", "#recycle", "$recycle.bin")


def measure(path):
    """(taille, nombre de vidéos, date de la vidéo la plus récente) d'un
    fichier ou d'un dossier (sans suivre les liens)."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0, 0, 0.0
    if not os.path.isdir(path) or os.path.islink(path):
        video = is_video(os.path.basename(path))
        return st.st_size, int(video), st.st_mtime if video else 0.0
    size = videos = 0
    newest = 0.0
    for root, dirs, files in os.walk(path):
        for name in files:
            try:
                fst = os.lstat(os.path.join(root, name))
            except OSError:
                continue
            size += fst.st_size
            if is_video(name):
                videos += 1
                newest = max(newest, fst.st_mtime)
    return size, videos, newest


def _make(label, paths, children=None, whole=True):
    size = videos = 0
    newest = 0.0
    for p in paths:
        s, v, m = measure(p)
        size, videos, newest = size + s, videos + v, max(newest, m)
    return Item(label, paths, size, videos, newest, children, whole)


def _listdir(folder):
    try:
        return sorted((n for n in os.listdir(folder) if not _hidden(n)), key=natural_key)
    except OSError:
        return []


def _with_sidecars(folder, names, stem):
    """Le fichier vidéo et ce qui porte son nom (.jpg, .fr.srt, .part...)."""
    return [os.path.join(folder, n) for n in names if n == stem or n.startswith(stem + ".")]


# ---------------------------------------------------------------- scanners
def scan_films(folder):
    """<dossier>/Films : un élément par film."""
    names = _listdir(folder)
    items = []
    for name in names:
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            items.append(_make(name, [path]))
        elif is_video(name):  # film posé sans son dossier
            stem = os.path.splitext(name)[0]
            items.append(_make(stem, _with_sidecars(folder, names, stem)))
    return items


def scan_shows(folder):
    """Séries ou animes : un élément par série, un sous-élément par saison."""
    items = []
    for name in _listdir(folder):
        show = os.path.join(folder, name)
        if not os.path.isdir(show):
            continue
        entries = _listdir(show)
        children = [_make(sub, [os.path.join(show, sub)]) for sub in entries
                    if os.path.isdir(os.path.join(show, sub))]
        loose = [n for n in entries if is_video(n)]
        if loose:  # épisodes posés directement dans le dossier de la série
            paths = []
            for n in loose:
                paths += [p for p in _with_sidecars(show, entries, os.path.splitext(n)[0]) if p not in paths]
            children.append(_make("(épisodes hors saison)", paths))
        item = _make(name, [show], children)
        items.append(item)
    return items


def scan_nba(nba_root):
    """Un élément par dossier « Season AAAA », un sous-élément par match."""
    items = []
    folders = [(name, os.path.join(nba_root, name)) for name in _listdir(nba_root)
               if os.path.isdir(os.path.join(nba_root, name))]
    folders.append(("(racine)", nba_root))
    for label, folder in folders:
        names = _listdir(folder)
        files = [n for n in names if os.path.isfile(os.path.join(folder, n))]
        games = {}
        for n in files:
            if is_video(n):
                base = _PART.sub("", os.path.splitext(n)[0])
                games.setdefault(base, [])
        # Les noms les plus longs d'abord : « A vs B - Game 5 » avant « A vs B ».
        bases = sorted(games, key=len, reverse=True)
        for n in files:
            for base in bases:
                rest = n[len(base):] if n.startswith(base) else None
                if rest is not None and (rest.startswith(".") or _PART_REST.match(rest)):
                    games[base].append(os.path.join(folder, n))
                    break
        children = [_make(base, paths) for base, paths in games.items()]
        if not children:
            continue
        children.sort(key=lambda c: natural_key(c.label), reverse=True)
        # Seuls les matchs sont supprimés (puis le dossier s'il est vide) :
        # taille et date sont donc celles des matchs.
        items.append(Item(label, [], sum(c.size for c in children), sum(c.videos for c in children),
                          max(c.mtime for c in children), children, whole=False))
    items.sort(key=lambda i: natural_key(i.label), reverse=True)
    return items


def temp_files(roots, older_than_days=0):
    """Fichiers temporaires (téléchargements interrompus) sous les dossiers."""
    limit = time.time() - older_than_days * DAY
    found = []
    seen = set()
    for root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not _hidden(d)]
            for name in files:
                path = os.path.join(folder, name)
                if not TEMP_FILE.search(name) or path in seen:
                    continue
                try:
                    if os.lstat(path).st_mtime <= limit:
                        found.append(path)
                        seen.add(path)
                except OSError:
                    pass
    return found


# ---------------------------------------------------------------- deletion
def deletion_plan(items, selected):
    """Ce qu'il faut supprimer pour les éléments choisis (selected : ensemble
    d'éléments « feuilles » : films, saisons, matchs).
    Retourne [(libellé, élément, chemins)]."""
    plan = []
    for item in items:
        leaves = item.leaves
        chosen = [leaf for leaf in leaves if leaf in selected]
        if not chosen:
            continue
        if item.children and len(chosen) == len(leaves) and item.whole and item.paths:
            plan.append((f"{item.label} (en entier)", item, list(item.paths)))
        elif not item.children:
            plan.append((item.label, item, list(item.paths)))
        else:
            for leaf in chosen:
                plan.append((f"{item.label} › {leaf.label}", leaf, list(leaf.paths)))
    return plan


def _inside(path, root):
    """path est dans root (et n'est pas root). Le dernier élément n'est pas
    résolu : un lien symbolique de la bibliothèque est « dedans » (seul le
    lien est supprimé, jamais ce vers quoi il pointe)."""
    path = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))), os.path.basename(path))
    root = os.path.realpath(root)
    return path != root and os.path.commonpath([path, root]) == root


def delete_paths(paths, roots):
    """Supprime fichiers et dossiers, seulement s'ils sont dans un des
    dossiers roots (jamais roots eux-mêmes). Retourne (octets libérés, erreurs)."""
    freed, errors = 0, []
    parents = set()
    for path in paths:
        if not os.path.lexists(path):
            continue
        if not any(_inside(path, r) for r in roots if r):
            errors.append(f"{path} : pas dans une bibliothèque (ou c'est la bibliothèque elle-même), pas supprimé")
            continue
        size = measure(path)[0]
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            freed += size
            parents.add(os.path.dirname(path))
        except OSError as e:
            errors.append(f"{path} : {e.strerror or e}")
    # Dossiers devenus vides (« Season 2026 » sans plus aucun match...),
    # en remontant jusqu'à la bibliothèque, qui elle reste.
    for folder in sorted(parents, key=len, reverse=True):
        while any(_inside(folder, r) for r in roots if r):
            try:
                os.rmdir(folder)  # seulement s'il est vide
            except OSError:
                break
            folder = os.path.dirname(folder)
    return freed, errors


def old_nba_games(nba_root, days):
    """Matchs NBA téléchargés il y a plus de `days` jours (date du fichier)."""
    limit = time.time() - days * DAY
    return [game for season in scan_nba(nba_root) for game in season.children
            if game.mtime and game.mtime < limit]


def disk_usage(paths):
    """[(dossier, total, utilisé, libre)] une fois par disque."""
    seen, out = set(), []
    for path in paths:
        if not path or not os.path.isdir(path):
            continue
        try:
            dev = os.stat(path).st_dev
            if dev in seen:
                continue
            seen.add(dev)
            u = shutil.disk_usage(path)
            out.append((path, u.total, u.used, u.free))
        except OSError:
            pass
    return out
