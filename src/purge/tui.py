"""Écran de purge, à la souris (ou au clavier) dans le terminal, SSH compris.

    ┌ onglets : Films · Séries · Anime · NBA
    │ [ ] Breaking Bad (2008)        5 saisons · 62 ép.   48,2 Go   il y a 4 mois
    │ ▾ [-] Chernobyl (2019)         1 saison · 5 ép.      6,1 Go   il y a 3 j
    │       [x] Season 01            5 ép.                  6,1 Go
    └ [ Supprimer ]  [ Tout décocher ]  [ Tri : taille ]  [ Quitter ]

Clic sur une ligne = cocher / décocher (une série = toutes ses saisons) ;
clic sur ▸ = afficher les saisons. Rien n'est supprimé sans confirmation.
"""
import curses
import locale
import os
import time
import unicodedata

from src.purge import library as lib


def days_label(days):
    from src.purge.app import days_label as label
    return label(days)

SORTS = ("taille", "nom", "date")


# ---------------------------------------------------------------- text width
def _cw(c):
    if unicodedata.combining(c):
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1


def dwidth(s):
    return sum(_cw(c) for c in s)


def clip(s, n):
    out, w = [], 0
    for c in s:
        cw = _cw(c)
        if w + cw > n:
            break
        out.append(c)
        w += cw
    return "".join(out)


def fit(s, n, right=False):
    """s sur exactement n colonnes (coupé avec … si trop long)."""
    if n <= 0:
        return ""
    if dwidth(s) > n:
        s = clip(s, n - 1) + "…"
    pad = " " * (n - dwidth(s))
    return pad + s if right else s + pad


# ---------------------------------------------------------------- data
class Tab:
    def __init__(self, name, kind, root, scan):
        self.name, self.kind, self.root, self.scan = name, kind, root, scan
        self.items = []
        self.expanded = set()
        self.selected = set()
        self.cursor = 0
        self.top = 0
        self.sort = "nom" if kind == "nba" else "taille"

    def load(self):
        self.items = self.scan(self.root)
        self.selected.clear()
        labels = {i.label for i in self.items}
        self.expanded &= labels

    @property
    def size(self):
        return sum(i.size for i in self.items)

    def sorted_items(self):
        if self.sort == "taille":
            return sorted(self.items, key=lambda i: -i.size)
        if self.sort == "date":
            return sorted(self.items, key=lambda i: i.mtime or float("inf"))
        return sorted(self.items, key=lambda i: lib.natural_key(i.label), reverse=self.kind == "nba")

    def rows(self):
        out = []
        for item in self.sorted_items():
            out.append((item, 0, None))
            if item.children and item.label in self.expanded:
                out += [(child, 1, item) for child in item.children]
        return out

    def state(self, item):
        """'x' (tout coché), '-' (en partie), ' ' (rien)."""
        leaves = item.leaves
        n = sum(1 for leaf in leaves if leaf in self.selected)
        return "x" if n == len(leaves) else "-" if n else " "

    def toggle(self, item):
        leaves = item.leaves
        if all(leaf in self.selected for leaf in leaves):
            self.selected.difference_update(leaves)
        else:
            self.selected.update(leaves)

    def plan(self):
        return lib.deletion_plan(self.items, self.selected)

    def content(self, item, depth):
        if self.kind == "films":
            return ""
        if self.kind == "nba":
            if depth == 0:
                n = len(item.children)
                return f"{n} match" + ("s" if n > 1 else "")
            return f"{item.videos} parties" if item.videos > 1 else ""
        if depth == 0 and item.children:
            n = len([c for c in item.children if not c.label.startswith("(")])
            seasons = f"{n} saison{'s' if n > 1 else ''}"
            return f"{seasons} · {item.videos} ép." if item.videos else seasons
        return f"{item.videos} ép." if item.videos else "vide"


# ---------------------------------------------------------------- app
class App:
    def __init__(self, scr, tabs, roots, nba_days):
        self.scr = scr
        self.tabs = tabs
        self.roots = roots
        self.nba_days = nba_days
        self.t = 0
        self.zones = []          # (y, x0, x1, action)
        self.message = ""
        self.temp = []
        self.temp_size = 0
        self.disks = []
        self.list_y = self.list_h = 0

    # ----------------------------------------------------------- helpers
    @property
    def tab(self):
        return self.tabs[self.t]

    def put(self, y, x, text, attr=0):
        h, w = self.scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return x
        text = clip(text, w - x - (1 if y == h - 1 else 0))
        try:
            self.scr.addstr(y, x, text, attr)
        except curses.error:
            pass
        return x + dwidth(text)

    def button(self, y, x, label, action, attr=None):
        text = f"[ {label} ]"
        end = self.put(y, x, text, curses.A_BOLD if attr is None else attr)
        self.zones.append((y, x, end, action))
        return end + 2

    def color(self, n):
        return curses.color_pair(n) if curses.has_colors() else 0

    def reload(self):
        self.put(self.scr.getmaxyx()[0] - 2, 0, " Lecture des dossiers…", curses.A_BOLD)
        self.scr.refresh()
        for tab in self.tabs:
            tab.load()
        self.temp = lib.temp_files([t.root for t in self.tabs], older_than_days=1)
        self.temp_size = sum(lib.measure(p)[0] for p in self.temp)
        self.disks = lib.disk_usage(self.roots)
        for tab in self.tabs:
            tab.cursor = min(tab.cursor, max(0, len(tab.rows()) - 1))

    def plan(self):
        out = []
        for tab in self.tabs:
            out += [(tab.name, label, item, paths) for label, item, paths in tab.plan()]
        return out

    # ----------------------------------------------------------- drawing
    def draw(self):
        scr = self.scr
        scr.erase()
        self.zones = []
        h, w = scr.getmaxyx()
        if h < 12 or w < 50:
            self.put(0, 0, "Fenêtre trop petite (50 × 12 au moins).")
            scr.refresh()
            return
        y = 0
        self.put(y, 0, " PURGE · libérer de la place", curses.A_BOLD | self.color(3))
        hint = "Espace = cocher · d = supprimer · q = quitter"
        if w > 32 + dwidth(hint):
            self.put(y, w - 1 - dwidth(hint), hint, curses.A_DIM)
        y += 1
        for path, total, used, free in self.disks:
            pct = (total - free) * 100 // total if total else 0
            bar_w = 20
            fill = bar_w * pct // 100
            x = self.put(y, 1, "Disque ")
            x = self.put(y, x, f"{lib.human_size(free)} libres", curses.A_BOLD | self.color(2 if pct >= 90 else 1))
            x = self.put(y, x, f" sur {lib.human_size(total)}  ")
            x = self.put(y, x, "█" * fill, self.color(2 if pct >= 90 else 1))
            x = self.put(y, x, "░" * (bar_w - fill), curses.A_DIM)
            self.put(y, x, f" {pct} %  ({path})", curses.A_DIM)
            y += 1
        y += 1
        # tabs
        x = 1
        for i, tab in enumerate(self.tabs):
            chosen = len(tab.selected)
            label = f" {i + 1}. {tab.name} · {lib.human_size(tab.size)}" + (f" · {chosen} coché(s)" if chosen else "") + " "
            attr = curses.A_REVERSE | curses.A_BOLD if i == self.t else curses.A_DIM
            end = self.put(y, x, label, attr)
            self.zones.append((y, x, end, lambda i=i: self.switch(i)))
            x = end + 1
        y += 1
        tab = self.tab
        self.put(y, 0, "─" * (w - 1), curses.A_DIM)
        y += 1
        right_w = 18 + 10 + 15
        name_w = w - 8 - right_w
        head = fit("Nom", name_w + 6) + fit("Contenu", 18) + fit("Taille", 9, right=True) + "  " + "Téléchargé"
        self.put(y, 2, head, curses.A_DIM)
        y += 1
        self.list_y = y
        self.list_h = h - 3 - y
        rows = tab.rows()
        if tab.cursor >= len(rows):
            tab.cursor = max(0, len(rows) - 1)
        if tab.cursor < tab.top:
            tab.top = tab.cursor
        if tab.cursor >= tab.top + self.list_h:
            tab.top = tab.cursor - self.list_h + 1
        tab.top = max(0, min(tab.top, max(0, len(rows) - self.list_h)))
        if not rows:
            self.put(y + 1, 4, f"Rien dans {tab.root}", curses.A_DIM)
        limit = time.time() - self.nba_days * lib.DAY
        for r, (item, depth, parent) in enumerate(rows[tab.top:tab.top + self.list_h]):
            idx = tab.top + r
            ry = y + r
            cur = idx == tab.cursor
            base = curses.A_REVERSE if cur else 0
            state = tab.state(item)
            arrow = (" ▾" if item.label in tab.expanded else " ▸") if item.children and depth == 0 else "  "
            indent = "    " * depth
            nw = name_w - len(indent)
            old = tab.kind == "nba" and item.mtime and item.mtime < limit
            self.put(ry, 0, " " * (w - 1), base)
            self.put(ry, 0, arrow, base | curses.A_BOLD)
            box_attr = base | (curses.A_BOLD | self.color(1) if state != " " else 0)
            x = self.put(ry, 3, indent + f"[{state}] ", box_attr)
            x = self.put(ry, x, fit(item.label, nw), base | (curses.A_BOLD if depth == 0 else 0))
            x = self.put(ry, x + 1, fit(tab.content(item, depth), 18), base | curses.A_DIM)
            x = self.put(ry, x, fit(lib.human_size(item.size), 9, right=True), base | curses.A_BOLD)
            self.put(ry, x + 2, lib.human_age(item.mtime), base | (self.color(2) if old else curses.A_DIM))
            self.zones.append((ry, 0, w, lambda idx=idx, item=item, depth=depth:
                               ("row", idx, item, depth)))
        if len(rows) > self.list_h:
            self.put(y + self.list_h - 1, w - 12, f" {tab.top + 1}-{min(len(rows), tab.top + self.list_h)}/{len(rows)} ",
                     curses.A_DIM)
        # status
        plan = self.plan()
        total = sum(item.size for _, _, item, _ in plan)
        sy = h - 2
        if self.message:
            self.put(sy, 1, self.message, curses.A_BOLD | self.color(1))
        elif plan:
            self.put(sy, 1, f"Sélection : {len(plan)} élément(s) · {lib.human_size(total)} à libérer", curses.A_BOLD)
        else:
            hint = "Clic sur une ligne = cocher · clic sur ▸ = voir les saisons · molette = défiler"
            self.put(sy, 1, hint, curses.A_DIM)
        # buttons
        by = h - 1
        x = 1
        x = self.button(by, x, f"Supprimer ({lib.human_size(total)})" if plan else "Supprimer", self.confirm_delete,
                        curses.A_BOLD | (self.color(4) if plan else curses.A_DIM))
        if plan:
            x = self.button(by, x, "Décocher", self.clear)
        x = self.button(by, x, f"Tri : {tab.sort}", self.cycle_sort)
        if tab.kind == "nba":
            x = self.button(by, x, f"Cocher > {days_label(self.nba_days)}", self.check_old)
        if self.temp:
            x = self.button(by, x, f"Temporaires {lib.human_size(self.temp_size)}", self.confirm_temp)
        self.button(by, x, "Quitter", self.quit)
        scr.refresh()

    # ----------------------------------------------------------- actions
    def switch(self, i):
        self.t = i % len(self.tabs)
        self.message = ""

    def clear(self):
        for tab in self.tabs:
            tab.selected.clear()

    def cycle_sort(self):
        tab = self.tab
        tab.sort = SORTS[(SORTS.index(tab.sort) + 1) % len(SORTS)]
        tab.cursor = tab.top = 0

    def check_old(self):
        limit = time.time() - self.nba_days * lib.DAY
        n = 0
        for season in self.tab.items:
            for game in season.leaves:
                if game.mtime and game.mtime < limit:
                    self.tab.selected.add(game)
                    n += 1
        self.message = f"{n} match(s) téléchargé(s) il y a plus de {days_label(self.nba_days)} coché(s)."

    def quit(self):
        raise SystemExit

    def toggle_row(self, idx, item, depth, x):
        tab = self.tab
        tab.cursor = idx
        self.message = ""
        if depth == 0 and item.children and x <= 2:
            self.expand(item, None)
        else:
            tab.toggle(item)

    def expand(self, item, value):
        exp = self.tab.expanded
        if value is None:
            value = item.label not in exp
        if value:
            exp.add(item.label)
        else:
            exp.discard(item.label)

    def dialog(self, title, lines, ok_label):
        """Boîte de confirmation. True si confirmé."""
        focus = 1  # Annuler par défaut
        while True:
            h, w = self.scr.getmaxyx()
            bw = min(w - 4, max(60, max([dwidth(l) for l in lines] + [40]) + 6))
            shown = lines[:max(1, h - 10)]
            if len(shown) < len(lines):
                shown = shown[:-1] + [f"… et {len(lines) - len(shown) + 1} autre(s)"]
            bh = len(shown) + 5
            by, bx = max(0, (h - bh) // 2), max(0, (w - bw) // 2)
            for i in range(bh):
                edge = "┌┐" if i == 0 else "└┘" if i == bh - 1 else "││"
                fill = "─" if i in (0, bh - 1) else " "
                self.put(by + i, bx, edge[0] + fill * (bw - 2) + edge[1], self.color(4) if i == 0 else 0)
            self.put(by, bx + 2, f" {title} ", curses.A_BOLD | self.color(4))
            for i, line in enumerate(shown):
                self.put(by + 2 + i, bx + 2, fit(line, bw - 4))
            self.zones = []
            yb = by + bh - 2
            x = bx + 2
            x = self.button(yb, x, ok_label, lambda: 0,
                            curses.A_BOLD | (self.color(4) | curses.A_REVERSE if focus == 0 else self.color(4)))
            self.button(yb, x, "Annuler", lambda: 1, curses.A_BOLD | (curses.A_REVERSE if focus == 1 else 0))
            self.put(yb, bx + bw - 22, "o = oui · n = non", curses.A_DIM)
            self.scr.refresh()
            key = self.scr.get_wch()
            if key in ("o", "O", "y", "Y"):
                return True
            if key in ("n", "N", "q", "\x1b"):
                return False
            if key in (curses.KEY_LEFT, curses.KEY_RIGHT, "\t"):
                focus = 1 - focus
            elif key in ("\n", "\r", curses.KEY_ENTER):
                return focus == 0
            elif key == curses.KEY_MOUSE:
                hit = self.hit()
                if hit is not None and hit[0] != "wheel":
                    return hit[1]() == 0

    def confirm_delete(self):
        plan = self.plan()
        if not plan:
            self.message = "Rien de coché : cliquez sur des lignes pour les choisir."
            return
        total = sum(item.size for _, _, item, _ in plan)
        lines = [f"{tab_name} › {label} — {lib.human_size(item.size)}" for tab_name, label, item, _ in plan]
        lines += ["", f"Total : {lib.human_size(total)} — suppression DÉFINITIVE (pas de corbeille)."]
        if not self.dialog("Supprimer ?", lines, f"Supprimer {lib.human_size(total)}"):
            self.message = "Annulé : rien n'a été supprimé."
            return
        self.run_delete([p for _, _, _, paths in plan for p in paths])

    def confirm_temp(self):
        lines = [os.path.join(os.path.basename(os.path.dirname(p)), os.path.basename(p)) for p in self.temp]
        lines += ["", f"Fichiers de téléchargements interrompus (plus d'un jour) : {lib.human_size(self.temp_size)}.",
                  "Un téléchargement en cours n'est pas concerné."]
        if self.dialog("Supprimer les fichiers temporaires ?", lines, "Supprimer"):
            self.run_delete(list(self.temp))

    def run_delete(self, paths):
        h = self.scr.getmaxyx()[0]
        self.put(h - 2, 1, " Suppression en cours…".ljust(40), curses.A_BOLD)
        self.scr.refresh()
        before = sum(free for _, _, _, free in self.disks)
        freed, errors = lib.delete_paths(paths, [t.root for t in self.tabs])
        self.reload()
        after = sum(free for _, _, _, free in self.disks)
        self.message = f"✓ {lib.human_size(freed)} supprimés" + (
            f" (espace libre : +{lib.human_size(after - before)})" if after > before else "")
        if errors:
            self.dialog("Certains fichiers n'ont pas pu être supprimés", errors[:50], "OK")

    def hit(self):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error:
            return None
        click = curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED | curses.BUTTON1_DOUBLE_CLICKED
        if bstate & curses.BUTTON4_PRESSED:
            return "wheel", -3
        if bstate & getattr(curses, "BUTTON5_PRESSED", 0x200000):
            return "wheel", 3
        if not bstate & click:
            return None
        for y, x0, x1, action in reversed(self.zones):
            if y == my and x0 <= mx < x1:
                return mx, action
        return None

    # ----------------------------------------------------------- loop
    def loop(self):
        curses.curs_set(0)
        self.scr.keypad(True)
        curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
        curses.mouseinterval(0)
        if curses.has_colors():
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = curses.COLOR_BLACK
            curses.init_pair(1, curses.COLOR_GREEN, bg)
            curses.init_pair(2, curses.COLOR_YELLOW, bg)
            curses.init_pair(3, curses.COLOR_MAGENTA, bg)
            curses.init_pair(4, curses.COLOR_RED, bg)
        self.reload()
        while True:
            self.draw()
            try:
                key = self.scr.get_wch()
            except curses.error:
                continue
            except KeyboardInterrupt:
                return
            try:
                self.handle(key)
            except SystemExit:
                return

    def handle(self, key):
        tab = self.tab
        rows = tab.rows()
        cur = rows[tab.cursor] if rows else None
        if key == curses.KEY_MOUSE:
            hit = self.hit()
            if hit is None:
                return
            if hit[0] == "wheel":
                tab.top = max(0, tab.top + hit[1])
                tab.cursor = min(max(tab.cursor, tab.top), tab.top + max(0, self.list_h - 1), max(0, len(rows) - 1))
                return
            mx, action = hit
            result = action()
            if isinstance(result, tuple) and result[0] == "row":
                self.toggle_row(result[1], result[2], result[3], mx)
            return
        if key == curses.KEY_RESIZE:
            return
        self.message = ""
        if key in ("q", "Q", "\x1b"):
            raise SystemExit
        if key in (curses.KEY_UP, "k"):
            tab.cursor = max(0, tab.cursor - 1)
        elif key in (curses.KEY_DOWN, "j"):
            tab.cursor = min(len(rows) - 1, tab.cursor + 1) if rows else 0
        elif key == curses.KEY_PPAGE:
            tab.cursor = max(0, tab.cursor - max(1, self.list_h - 1))
        elif key == curses.KEY_NPAGE:
            tab.cursor = min(len(rows) - 1, tab.cursor + max(1, self.list_h - 1)) if rows else 0
        elif key == curses.KEY_HOME:
            tab.cursor = 0
        elif key == curses.KEY_END:
            tab.cursor = max(0, len(rows) - 1)
        elif key in ("\t", curses.KEY_BTAB):
            self.switch(self.t + (1 if key == "\t" else -1))
        elif isinstance(key, str) and key.isdigit() and 1 <= int(key) <= len(self.tabs):
            self.switch(int(key) - 1)
        elif key in (" ", "x") and cur:
            tab.toggle(cur[0])
            tab.cursor = min(len(rows) - 1, tab.cursor + 1)
        elif key in (curses.KEY_RIGHT, "+") and cur:
            item = cur[2] or cur[0]
            self.expand(item, True)
        elif key in (curses.KEY_LEFT, "-") and cur:
            item, _, parent = cur
            if parent:
                tab.cursor = rows.index((parent, 0, None))
                item = parent
            self.expand(item, False)
        elif key in ("\n", "\r", curses.KEY_ENTER) and cur:
            item, depth, _ = cur
            if depth == 0 and item.children:
                self.expand(item, None)
            else:
                tab.toggle(item)
        elif key in ("d", "D", curses.KEY_DC):
            self.confirm_delete()
        elif key in ("s", "S"):
            self.cycle_sort()
        elif key in ("u", "U"):
            self.clear()
        elif key in ("v", "V") and tab.kind == "nba":
            self.check_old()
        elif key in ("t", "T") and self.temp:
            self.confirm_temp()
        elif key in ("r", "R"):
            self.reload()


def run(tabs, nba_days=90):
    """tabs : [Tab]. Retourne quand l'utilisateur quitte."""
    os.environ.setdefault("ESCDELAY", "25")  # Échap sans attendre 1 s
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    roots = [t.root for t in tabs]
    curses.wrapper(lambda scr: App(scr, tabs, roots, nba_days).loop())
