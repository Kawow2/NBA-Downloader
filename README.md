# 🎌🏀🎬 Anime · NBA · Films & Séries → Plex

Un seul programme, un menu au démarrage :

- **🎌 Anime** : le téléchargeur Anime-Sama / Nakanime de [SertraFurr/anime-sama-nakanime-downloader](https://github.com/SertraFurr/anime-sama-nakanime-downloader) (documentation plus bas), avec en plus des **téléchargements en parallèle** ;
- **🏀 NBA** : les replays de [basketball-video.com](https://basketball-video.com) en **.mp4** rangés et nommés pour Plex ;
- **🎬 Films & Séries** : films et séries en **.mp4**, rangés en bibliothèques Plex **Films** et **Séries**, au choix en **VF** ([nakios.rent](https://nakios.rent) streaming **+** zone-telechargement en direct via débrideur pour la 4K / BluRay / REMUX) ou en **VOSTFR / VOST** ([moviepluto](https://moviepluto.cc), avec **sous-titres FR + VO** en sidecar lus par Plex). Le programme demande la langue, puis une recherche trouve le titre et propose les qualités / lecteurs.

Chaque catégorie a **son propre dossier** (sa bibliothèque Plex), demandé la première fois qu'on l'utilise et modifiable dans **Réglages**.

```
╔══════════════════════════════════════════════════════════════╗
║            ANIME · NBA · FILMS & SÉRIES  DOWNLOADER           ║
╚══════════════════════════════════════════════════════════════╝
  1. 🎌 Anime           (anime-sama, nakanime)        → /srv/plex/Anime
  2. 🏀 NBA             (basketball-video.com)        → /srv/plex/Sports/NBA
  3. 🎬 Films           (VF : nakios, zone · VOSTFR : moviepluto) → /srv/plex/Films
  4. 📺 Séries          (VF : nakios · VOSTFR : moviepluto)       → /srv/plex/Séries
  5. ⚙️  Réglages (dossiers, parallélisme, qualité)
  6. 🧹 Libérer de la place (supprimer des saisons, films, matchs)
  q. Quitter
```

**Films** et **Séries** sont deux entrées distinctes : elles lancent le même téléchargeur mais la recherche est déjà **filtrée** sur le type choisi (inutile de le repréciser). `python main.py films` (sans passer par le menu) cherche les deux à la fois ; `--kind film|serie` force un type.

## Lancement

### Linux / macOS (ex. portable serveur Plex, via SSH)

```bash
sudo apt install git python3-venv ffmpeg tmux     # Debian/Ubuntu (dnf, pacman... selon la distribution)
git clone https://github.com/Kawow2/NBA-Downloader.git && cd NBA-Downloader
./start.sh --tmux
```

`start.sh` crée l'environnement virtuel `.venv` au premier lancement, y installe `requirements.txt`, puis lance `main.py`.
Avec `--tmux`, le programme tourne dans une session tmux : **si la connexion SSH coupe, les téléchargements continuent**. Se détacher : `Ctrl+B` puis `D` ; revenir : `./start.sh --tmux`.

### Windows (PowerShell)

Prérequis : Python 3.8+ (`winget install Python.Python.3.12`) et, fortement conseillé, ffmpeg (`winget install Gyan.FFmpeg`).

```powershell
cd C:\chemin\vers\NBA-Downloader
.\start.ps1
```

Si Windows refuse d'exécuter le script : `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Équivalent manuel (les deux systèmes) : `python -m venv .venv`, activer le venv, `pip install -r requirements.txt`, `python main.py`.

### Raccourcis

| Commande | Rôle |
| --- | --- |
| `python main.py` | menu Anime / NBA / Films & Séries |
| `python main.py anime [options]` | directement les animes (`--search`, `--url`, `--episodes`... voir plus bas) |
| `python main.py nba [options]` | directement la NBA (`--url`, `--quality`, `--threads`... voir plus bas) |
| `python main.py nba-watch [options]` | nouveaux matchs des équipes suivies, téléchargés tout seuls (chaque heure de 8 h à 23 h) + mail (voir « Surveillance automatique ») |
| `python main.py films [options]` | directement les films & séries (`--search`, `--url`, `--season`, `--episodes`... voir plus bas) |
| `python main.py purge` | libérer de la place : écran à la souris pour supprimer films, saisons, matchs (voir « Libérer de la place ») |
| `python main.py purge --nba` | supprime les matchs NBA téléchargés il y a plus de 3 mois |
| `python main.py --set-anime-dir DOSSIER` | dossier par défaut des animes |
| `python main.py --set-nba-dir DOSSIER` | dossier par défaut de la NBA |
| `python main.py --set-films-dir DOSSIER` | dossier par défaut des films & séries |
| `python main.py --faststart DOSSIER` | optimise les `.mp4` déjà téléchargés (voir « faststart » ci-dessous) |
| `--anime-dir` / `--nba-dir` / `--films-dir DOSSIER` | dossier pour ce lancement seulement (c'est ce que font les variables `CHEMIN_ANIME` / `CHEMIN_NBA` / `CHEMIN_FILMS` de `start.sh`, `$CheminAnime` / `$CheminNBA` / `$CheminFilms` de `start.ps1`) |

Sans `anime`/`nba`/`films`, les options propres à un seul programme (ex. `--quality`, `--season`), ou l'adresse donnée à `--url`, suffisent à choisir.

## Réglages (menu `4`)

| Réglage | Défaut |
| --- | --- |
| Dossier des animes | demandé au 1er lancement (proposé : `~/Videos/Anime`) |
| Dossier NBA | demandé au 1er lancement (proposé : `~/Videos/NBA`) |
| Dossier Films & Séries | demandé au 1er lancement (proposé : `~/Videos`, contient `Films/` et `Séries/`) |
| Anime : morceaux téléchargés en parallèle par épisode | 32 |
| Anime : épisodes téléchargés en même temps | 2 |
| NBA : morceaux téléchargés en parallèle | 32 |
| NBA : qualité max | 1080p |
| Films : morceaux téléchargés en parallèle | 32 |
| Films : qualité max | 1080p |
| Films : endpoint des lecteurs (avancé) | auto |
| NBA : suppression auto des matchs après (réglage `17`) | 90 jours = 3 mois, vérifié chaque semaine (0 = jamais) |

Tout est mémorisé dans `src/utils/config/config.json`. Le réglage `11` optimise les `.mp4` déjà présents dans les trois dossiers.

### Faststart (« Web Optimized »)

Chaque `.mp4` téléchargé (anime, NBA et films/séries) a son index au **début** du fichier : Plex démarre la lecture tout de suite au lieu de parcourir tout le fichier. Les fichiers qui ne l'ont pas sont réécrits automatiquement à la fin du téléchargement (copie sans ré-encodage, quelques secondes à une minute selon le disque). Pour les fichiers téléchargés avant cette version : `python main.py --faststart "/mnt/plexmedia/Vidéos"` (ou `4. Réglages` → `11`).

La même commande **répare le son** des épisodes anime convertis par les versions précédentes (son muet ou qui grésille) : la conversion `.ts` → `.mp4` y enregistrait une fréquence audio fausse (48000 Hz au lieu de 44100 Hz, par ex.). La vraie fréquence est retrouvée d'après la durée, et les données audio sont gardées telles quelles, sans ré-encodage.

Elle **retague aussi le HEVC `hev1` → `hvc1`** (sans ré-encodage) : beaucoup de flux VOSTFR (moviepluto) sont en HEVC taggé `hev1`, que certains clients Plex (navigateur, Apple, TV) lisent mal — **image ou son absents**. Le retag corrige ça et il est appliqué automatiquement aux téléchargements moviepluto. Pour un fichier déjà pris : `4. Réglages → 16` (ou `python main.py --faststart "<dossier>"`).

## Serveur Plex sur un portable Linux

Disposition conseillée (deux bibliothèques Plex de type **Séries TV**) :

```
/srv/plex/Anime/                ← dossier des animes   = bibliothèque « Anime »
    Dragon Ball/Season 01/Dragon Ball - S01E01.mp4
    Dragon Ball/Specials/Dragon Ball - S00E01.mp4      (films, OAV)
/srv/plex/Sports/NBA/           ← dossier NBA          (bibliothèque « Sports » = /srv/plex/Sports)
    Season 2026/NBA - 2026-06-13 - New York Knicks vs San Antonio Spurs - NBA Finals Game 5.mp4
```

- Plex tourne sous l'utilisateur `plex` : il doit pouvoir lire ces dossiers, ex. `sudo chmod -R o+rX /srv/plex`.
- Anime-Sama peut demander le cookie Cloudflare `cf_clearance` et le User-Agent d'un navigateur : récupérez-les sur un PC **du même réseau** (le cookie est lié à l'adresse IP publique) avec le même navigateur.
- Les dossiers anime d'anciennes versions (`dragon-ball/saison1`) sont renommés automatiquement (`Dragon Ball/Season 01`, épisodes compris) au prochain téléchargement de cet anime ; un dossier `Season 1` créé par Sonarr est gardé tel quel.
- Identification Plex des animes (fichier `.match` MyAnimeList, ou tag TVDB/IMDb dans le nom du dossier) : réglage `3. Settings` du menu anime.

## Anime : téléchargements en parallèle

Par rapport au dépôt d'origine, sans rien avoir à répondre :

- les segments vidéo (lecteurs HLS : Vidmoly, VOE, Filemoon…) d'un épisode se téléchargent **32 à la fois** (avant : 10, et seulement en répondant « y »), sur des connexions réutilisées, avec des nouvelles tentatives espacées, et sont écrits sur le disque au fur et à mesure (avant : tout l'épisode restait en mémoire) ;
- les lecteurs à fichier unique (Sibnet, Sendvid…) se téléchargent sur **plusieurs connexions** à la fois (16 au plus), avec retour automatique à une seule connexion si l'hébergeur refuse ;
- les épisodes d'une saison se téléchargent **2 à la fois** ;
- la conversion `.ts` → `.mp4` utilise ffmpeg par défaut quand il est installé (plusieurs fois plus rapide que PyAV) ;
- la barre de chaque épisode affiche le débit (Mo/s) ;
- `Ctrl+C` arrête tout immédiatement.

Sur un serveur de test qui bride chaque connexion comme les hébergeurs : épisode HLS 10,7 s → 0,9 s, fichier unique 11,9 s → 2,5 s.

## 🧹 Libérer de la place (menu `6`)

`python main.py purge` (ou `6` dans le menu) ouvre un écran **à la souris** (SSH compris, dans tmux aussi) :

```
 PURGE · libérer de la place                     Espace = cocher · d = supprimer · q = quitter
 Disque 188 Go libres sur 1,0 To  ███████████████░░░░░ 81 %  (/srv/plex)

  1. Films · 412 Go   2. Séries · 296 Go · 1 coché(s)   3. Anime · 85 Go   4. NBA · 61 Go
  Nom                                              Contenu              Taille  Téléchargé
 ▾ [-] Breaking Bad (2008)                         5 saisons · 62 ép.  48,2 Go  il y a 4 mois
       [ ] Season 01                               7 ép.                5,1 Go  il y a 4 mois
       [x] Season 02                               13 ép.               9,8 Go  il y a 4 mois
 ▸ [ ] Chernobyl (2019)                            1 saison · 5 ép.     6,1 Go  il y a 3 j

 Sélection : 1 élément(s) · 9,8 Go à libérer
 [ Supprimer (9,8 Go) ]  [ Décocher ]  [ Tri : taille ]  [ Quitter ]
```

- **Onglets** Films / Séries / Anime / NBA (clic, ou touches `1`-`4`), avec la place prise par chacun et l'espace libre du disque.
- **Clic sur une ligne** = cocher / décocher. Une série cochée = toutes ses saisons ; **clic sur ▸** = afficher ses saisons pour n'en choisir que certaines. On peut cocher dans plusieurs onglets avant de supprimer.
- **Tri** par taille (les plus gros d'abord), nom ou date. Onglet NBA : `[ Cocher > 3 mois ]` coche les matchs téléchargés il y a plus de 3 mois.
- **Supprimer** demande une confirmation avec la liste et le total. La suppression est **définitive** (pas de corbeille). Une série dont toutes les saisons sont cochées est supprimée en entier (affiches, `.match` compris) ; un dossier devenu vide (« Season 2026 ») est retiré, jamais le dossier de la bibliothèque.
- `[ Temporaires ]` apparaît quand des fichiers de téléchargements interrompus (`.part`, `.ytdl`…) de plus d'un jour traînent.
- Clavier : ↑ ↓, `Espace` = cocher, → / ← = ouvrir / fermer, `Tab` = onglet suivant, `s` = tri, `d` = supprimer, `q` = quitter.

Plex retire les éléments supprimés au scan suivant (avec « Vider automatiquement la corbeille après chaque analyse », le réglage par défaut).

### NBA : suppression automatique après 3 mois

Les matchs **téléchargés il y a plus de 3 mois** (date du fichier, pas date du match) sont supprimés avec leurs parties et leur miniature, ainsi que les fichiers temporaires de plus de 2 jours :

- **automatiquement, une fois par semaine**, par **nba-watch** (rien à installer de plus), avec un **mail** « NBA : 4 vieux matchs supprimés (21 Go libérés) » qui **liste chaque match supprimé** (taille, date de téléchargement) et l'espace libre restant. Pas de mail quand il n'y avait rien à supprimer ;
- ou à la main : `python main.py purge --nba` (`--dry-run` = montre sans supprimer, `--days 30` = autre durée, `--yes` = sans confirmation).

La durée se change dans **Réglages → 17** (en jours : `90` = 3 mois, `0` = jamais). `nba-watch --list` affiche la date de la dernière et de la prochaine purge. Sans nba-watch, avec cron (le lundi, sans mail) : `30 7 * * 1 /chemin/NBA-Downloader/start.sh --no-tmux purge --nba --yes`

### Mail quand le disque est presque plein

À chaque passage de **nba-watch**, l'espace libre des disques des bibliothèques (NBA, Anime, Films & Séries) est vérifié. Sous **50 Go libres**, un mail « Serveur Plex : disque presque plein (38 Go libres) » part, avec la liste de **ce qui prend le plus de place** (films, séries, animes, saisons NBA) pour savoir quoi supprimer avec `./start.sh purge`. Il est renvoyé **au plus une fois par jour** tant que le disque reste presque plein. Seuil : `"disk_alert_free_gb"` dans `nba-watch.json` (`0` = jamais).

---

# 🏀 NBA

## Déroulement

1. **Menu** : `1` = les 10 derniers matchs du site, `2` = recherche (ex. `knicks spurs`) puis les 10 derniers résultats, `3` = **dernier match d'une équipe en automatique** (voir plus bas). On peut aussi coller directement l'URL d'un match.
2. **Match** : choisir le numéro dans la liste.
3. **Serveur** : choisir le serveur (VOE, Filemoon, OK.ru, Streamtape...).
4. **Parties** : taper les parties voulues, ex. `1-2-3` (= parties 1, 2 et 3), `2`, ou Entrée pour toutes.
5. **Chemin** : Entrée = dossier NBA, ou taper un autre chemin (le programme propose alors de le garder comme défaut).
6. **Nom du fichier** : le titre affiché dans la liste / la recherche (ou le match choisi sur une page qui en contient plusieurs). S'il ne suffit pas à identifier un match (pas de « A vs B » ou pas de date), le programme demande un nom.
7. **Téléchargement** en .mp4 (sans ré-encodage). Si plusieurs parties sont choisies, elles sont toujours fusionnées en un seul fichier. Les serveurs ne découpent pas le match de la même façon (3 parties sur l'un, 2 ou 1 sur l'autre) : si une partie échoue, le match est repris **en entier** depuis le serveur suivant, jamais complété avec une partie d'un autre serveur (sinon : morceaux en double, fichier de 4 h). Une fois le match terminé, ses fichiers temporaires (`.part`, `.ytdl`) sont supprimés ; ceux d'anciens téléchargements interrompus sont proposés à la suppression. Après un Ctrl+C, relancer le même match reprend le téléchargement.

## Organisation pour Plex

```
<dossier NBA>\Season 2026\NBA - 2026-06-13 - New York Knicks vs San Antonio Spurs - NBA Finals Game 5.mp4
```

Créez une bibliothèque Plex de type **Séries TV** sur le dossier qui **contient** le dossier NBA (ex. bibliothèque `/srv/plex/Sports` pour le dossier NBA `/srv/plex/Sports/NBA`). Plex reconnaît les épisodes datés (`AAAA-MM-JJ`). Les parties non fusionnées sont nommées `... - pt1.mp4`, `... - pt2.mp4`, que Plex regroupe.

## Dernier match d'une équipe, sans rien faire

Pour télécharger le **dernier match** d'une équipe sans répondre à aucune question : le programme cherche l'équipe, prend le match le plus récent, choisit le **premier serveur** et **toutes les parties**, et enregistre dans le dossier NBA.

1. **Recherche** : il regarde les **10 derniers matchs** du site ; si l'équipe y est, il prend son match le plus récent. Sinon, il regarde les **10 suivants**, et ainsi de suite (jusqu'aux 300 derniers matchs). Les pages ne sont lues qu'au besoin.
2. **Taille** : un match complet pèse plusieurs Go. **Moins de 1 Go** (toutes parties comprises), c'est un résumé, des extraits ou un fichier cassé : **pas téléchargé**. La taille annoncée par le serveur est vérifiée avant de télécharger ; quand le serveur ne l'annonce pas (VOE, Filemoon…), c'est le fichier téléchargé qui est vérifié, puis supprimé s'il est trop petit. Le serveur suivant est alors essayé ; si aucun ne propose plus de 1 Go, rien n'est gardé.

- Dans le menu : option **`3`**, puis le nom de l'équipe (ex. `Knicks`).
- En ligne de commande : `python main.py nba --search "Knicks" --auto`

```bash
python main.py nba --search "Lakers" --auto        # dernier match des Lakers, automatique
python main.py nba --url "https://basketball-video.com/..." --auto   # ce match, automatique
```

Sans `--auto`, `--search` trouve le match de la même façon puis pose les questions habituelles (serveur, parties, chemin), sans la règle des 1 Go. En automatique, si le premier serveur échoue, le match est quand même repris en entier depuis le serveur suivant, et les fichiers temporaires d'anciens téléchargements sont gardés au lieu de demander s'il faut les supprimer.

## Surveillance automatique : nouveaux matchs des équipes suivies + mail

Chaque jour à partir de **8 h**, puis toutes les **heures pile** jusqu'à 23 h, le serveur cherche le dernier match de chaque équipe suivie et le compare au dernier match **mémorisé** pour elle. Si c'est un autre match, il le **télécharge tout seul** (comme `--auto` : 1er serveur, toutes les parties, rien sous 1 Go), puis envoie le mail **« nouveau match Knicks téléchargé »**.

- **Une fois le match du jour trouvé** pour une équipe, elle n'est **plus cherchée avant le lendemain** 8 h. Quand toutes les équipes ont le leur, les passages suivants de la journée ne font plus rien (pas même une visite du site). L'heure de départ se change avec `HEURE_DEBUT=8` en haut de `install-watch.sh`, puis en relançant `./install-watch.sh`.

- **Équipe ajoutée** : son match du moment est seulement mémorisé, pas téléchargé. Ce sont les matchs **suivants** qui le sont.
- **Match entre deux équipes suivies** (Knicks contre Lakers) : téléchargé une seule fois, avec **un seul mail** (« nouveau match Knicks et Lakers téléchargé »).
- **Téléchargement raté** (pas encore de version complète de plus de 1 Go, serveurs en panne) : le match n'est pas mémorisé, il est retenté toutes les heures. Un mail d'alerte part après **3 échecs**, et le match est **abandonné** après 24 échecs (mail aussi).
- **Mail d'alerte** aussi quand **Cloudflare** bloque le site (il faut alors lancer le programme une fois à la main pour redonner le cookie), quand le **site** ne répond plus, quand le **dossier** est inaccessible (disque externe pas monté ?), ou en cas d'**erreur** inattendue. Une même alerte n'est renvoyée qu'au bout de 12 h.
- Un passage ne démarre pas tant que le précédent télécharge encore.
- **Une fois par semaine**, les matchs **téléchargés il y a plus de 3 mois** sont supprimés, avec un mail qui les liste (voir « Libérer de la place » ; Réglages → 17, `0` = jamais).
- **Mail d'alerte quand le disque est presque plein** (moins de 50 Go libres, une fois par jour au plus ; `disk_alert_free_gb`).

### Installation

```bash
./start.sh --no-tmux nba-watch --add "Knicks" "Lakers"    # équipes suivies (même recherche que --search)
./start.sh --no-tmux nba-watch --setup-mail               # adresse d'envoi, mot de passe d'application, destinataire
./start.sh --no-tmux nba-watch --test-mail                # vérifie la réception
./start.sh --no-tmux nba-watch --dry-run                  # ce qui serait fait, sans rien télécharger
./install-watch.sh                                        # timer systemd : un passage chaque heure pile de 8 h à 23 h
```

**Mail** : utilisez une adresse dédiée au serveur. `--setup-mail` propose :

| Fournisseur | Prix | Mot de passe à donner (jamais celui du compte) |
| --- | --- | --- |
| **Infomaniak** (Suisse, indépendant), adresse `@ik.me` / `@etik.com` / `@ikmail.com` | **gratuit** (compte « my kSuite », 500 mails / jour) | mot de passe d'appareil : my kSuite → ⋮ à côté de l'adresse → paramètres → « Gérer le mot de passe » |
| **Proton Mail** (Suisse) | **payant**, et seulement avec une adresse sur **votre propre domaine** (pas `@proton.me` / `@pm.me`) | jeton SMTP : Settings → IMAP/SMTP → SMTP tokens |
| Gmail | gratuit | mot de passe d'application (validation en 2 étapes, puis myaccount.google.com/apppasswords) |
| Autre (Posteo, mailbox.org, OVH, FAI…) | selon le fournisseur | serveur SMTP, port (587 = STARTTLS, 465 = SSL) et identifiants du fournisseur |

L'adresse qui **reçoit** les mails peut être n'importe laquelle (votre Proton, par exemple).

### Commandes

| Commande (`./start.sh --no-tmux nba-watch ...`) | Rôle |
| --- | --- |
| *(rien)* | un passage (c'est ce que lance le timer) |
| `--add ÉQUIPE...` / `--remove ÉQUIPE...` | ajoute / retire des équipes suivies |
| `--list` | équipes suivies, derniers matchs mémorisés, matchs en attente, réglage des mails |
| `--dry-run` | montre ce qui serait fait : rien n'est téléchargé, mémorisé ni envoyé |
| `--redownload ÉQUIPE` | oublie le dernier match mémorisé : le prochain passage le (re)télécharge, avec le mail (pratique pour tester) |
| `--setup-mail` / `--test-mail` | règle l'envoi des mails / envoie un mail de test |
| `--dest DOSSIER` | dossier de destination (sinon `dest` de la configuration, sinon le dossier NBA du programme) |

| Timer | |
| --- | --- |
| `./install-watch.sh --status` | état du timer, prochain passage |
| `sudo systemctl start nba-watch.service` | lancer un passage tout de suite |
| `tail -f logs/nba-watch.log` | suivre le log (date et heure sur chaque ligne) |
| `./install-watch.sh --uninstall` | supprimer le timer |

Sans systemd, avec cron (`crontab -e`) : `0 8-23 * * * /chemin/NBA-Downloader/start.sh --no-tmux nba-watch >> /chemin/NBA-Downloader/logs/nba-watch.log 2>&1`

### Fichiers (dans le dossier du programme, jamais envoyés sur git)

- `nba-watch.json` : la configuration, lisible seulement par vous (elle contient le mot de passe du mail). Modèle : `nba-watch.example.json`. Réglages : `teams`, `dest`, `failure_alert_after` (3), `max_attempts` (24), `alert_every_hours` (12), `disk_alert_free_gb` (50), `email`.
- `nba-watch-state.json` : les derniers matchs mémorisés par équipe et les matchs en attente.
- `logs/nba-watch.log` : le log, raccourci automatiquement au-delà de 10 Mo.

## Miniatures sans spoiler

Sans image fournie, Plex fabrique la miniature d'un épisode à partir d'une image prise dans la vidéo, souvent vers la fin du match : le score final est visible dans la liste avant même de lancer la lecture. Chaque match téléchargé reçoit donc sa propre miniature, une image `.jpg` du même nom posée à côté de la vidéo, prise **une minute après le début** (avant que quoi que ce soit ne soit joué). Plex l'utilise à la place de la sienne. Un match gardé en plusieurs parties reçoit la même image pour chaque partie, prise au début de la première (le début de la partie 2 montrerait le score à la mi-temps).

```
<dossier NBA>\Season 2026\NBA - 2026-06-13 - New York Knicks vs San Antonio Spurs.mp4
<dossier NBA>\Season 2026\NBA - 2026-06-13 - New York Knicks vs San Antonio Spurs.jpg   ← miniature sans spoiler
```

- **Matchs déjà téléchargés** : `python main.py nba --thumbnails "/srv/plex/Sports/NBA"` (seulement les vidéos sans image), puis dans Plex, sur la série NBA : `…` → **Actualiser les métadonnées**, pour remplacer les anciennes miniatures.
- La bibliothèque doit lire les fichiers locaux (« local media assets ») : c'est le cas par défaut avec l'agent *Personal Media Shows* ; avec l'agent *Plex Series*, vérifiez que « Use local assets » est coché dans les réglages avancés de la bibliothèque.
- Les **aperçus de la barre de lecture** (les images qui défilent quand on déplace le curseur) restent générés par Plex à partir de toute la vidéo. Pour ne rien voir non plus en déplaçant le curseur : réglages avancés de la bibliothèque → « Générer les miniatures d'aperçu vidéo » → *Jamais*.
- ffmpeg est nécessaire (sans lui, Plex garde sa propre miniature).

## Options (`python main.py nba ...`)

| Option | Rôle |
| --- | --- |
| `--search <ÉQUIPE>` | dernier match d'une équipe (ex. `"Knicks"`) : les derniers matchs du site sont parcourus 10 par 10 |
| `--auto` | ne rien demander : 1er serveur, toutes les parties, et pas de téléchargement sous 1 Go (avec `--search` ou `--url`) |
| `--url <URL>` | télécharger directement ce match |
| `--dest <chemin>` | dossier de destination sans poser la question |
| `--thumbnails <DOSSIER>` | crée les miniatures Plex sans spoiler des matchs déjà téléchargés dans DOSSIER, puis quitte |
| `--site <URL>` | si le site change de domaine (mémorisé) |
| `--quality 720\|1080\|1440\|2160\|best` | qualité max (défaut 1080p, mémorisée) ; `best` ≈ 20 Go par match chez OK.ru |
| `--threads <N>` | morceaux téléchargés en parallèle (défaut 32, mémorisé) ; pour un fichier direct (.mp4, ex. OK.ru), nombre de connexions simultanées (16 max) |
| `--debug` | enregistre les pages dans `./debug` et affiche les lecteurs détectés |

Si aucun lecteur n'est détecté sur une page (changement de mise en page du site), relancez avec `--debug` : les pages HTML sauvegardées dans `./debug` permettent d'adapter `src/nba/site.py`.
Si le site est derrière Cloudflare, le programme demande le cookie `cf_clearance` et le User-Agent du navigateur. Si un hébergeur ne marche plus, mettez yt-dlp à jour : `.venv/bin/python -m pip install -U "yt-dlp[default,curl-cffi]"` (Windows : `.\.venv\Scripts\python.exe -m pip ...`).


---

# 🎬 Films & Séries

Films et séries en `.mp4` prêts pour Plex, en **VF** ou en **VOSTFR / VOST**. À chaque lancement, le programme demande la **langue** voulue (menu ou `--lang vf|vostfr`), qui détermine les sources utilisées :

- **VF** — **[nakios.rent](https://nakios.rent)** (**streaming**, API au format TMDB, films **et** séries) **+ zone-telechargement** (**téléchargement direct** 1fichier / Uptobox / Rapidgator… via une **clé [AllDebrid](https://alldebrid.com)**, qualités souvent bien meilleures : **BluRay, 4K, REMUX** ; films seulement). Le téléchargement réutilise tout le moteur de la partie NBA (extracteurs VOE / Uqload / Filemoon / Vidmoly / Sibnet…, yt-dlp, multi-connexions, fusion, faststart).
- **VOSTFR / VOST** — **[moviepluto](https://moviepluto.cc)** (films **et** séries). moviepluto n'héberge rien : c'est une façade vers une quinzaine de **lecteurs tiers** indexés par **id TMDB** (vidzee, cinemaos, vidup, filmu…), présentés sous des noms de fruits (APPLE, BLUEBERRY…). Pour **chercher par titre**, moviepluto utilise TMDB : soit une **clé TMDB gratuite** (`--tmdb-key`, recommandé, indépendant), soit la session nakios si elle est encore valide ; sinon, **colle directement une URL moviepluto** (l'id TMDB y est). **Les sous-titres FR et VO sont téléchargés en fichiers « sidecar » à côté du `.mp4`** (voir plus bas), activables/désactivables dans Plex.

En VF, une **recherche interroge les deux sites à la fois** : chaque résultat est étiqueté par sa source (`[Nakios]` / `[Zone-Téléchargement]`), et pour le titre choisi la liste des qualités disponibles s'affiche, **meilleure d'abord**. Chaque source reste utilisable seule : sans session Nakios mais avec une clé AllDebrid, seul zone-telechargement est actif, et inversement.

## Déroulement

1. **Menu principal** : choisis **3 = Films** ou **4 = Séries** — la recherche est alors déjà filtrée sur ce type (bandeau « Filtre : … uniquement »).
2. **Langue** : `1 = VF` (nakios / zone) ou `2 = VOSTFR / VOST` (moviepluto). Demandé une fois par session (sautée si `--lang` est passé ou si une langue par défaut est fixée dans les Réglages). Puis `1` = rechercher par titre, ou colle directement une URL : moviepluto (`.../watch/<slug>/<id>[/<saison>/<épisode>]`), `nakios.rent` (`.../series/<id>`, `.../film/<id>`) ou zone-telechargement (`.../?p=film&id=<id>-<slug>`). (`python main.py films` sans le menu cherche les deux types ; `--kind film|serie` force un type.)
2. **Résultat** : les résultats sont **regroupés par source** (un en-tête par site, ~**10 par source**, soit jusqu'à 20 au total avec les deux), chaque ligne indiquant **Film** ou **Série** et l'année. Choisir le numéro (la numérotation est globale, 1..N).
3. **Série** : choisir la/les **saison(s)** (ex. `1`, `1-3`, Entrée = toutes), puis les **épisodes** (ex. `1-5`, `1,3,5`, Entrée = tous).
4. **Chemin** : Entrée = dossier Films & Séries, ou un autre chemin.
5. **Lecteur / qualité** : si le titre propose **plusieurs lecteurs**, la liste s'affiche (`lecteur · qualité · langue`, ex. `Uqload · 1080p · VOSTFR`) pour en choisir un, ou `0` = auto. Ils sont classés **meilleure qualité d'abord** ; pour une série, le choix est demandé **une fois** et s'applique à tous les épisodes. S'il n'y a qu'un lecteur (souvent un seul fichier par titre), rien n'est demandé.
6. **Téléchargement** en `.mp4` : le lecteur choisi est pris en priorité, les autres servent de secours en cas d'échec. Les fichiers déjà présents sont ignorés ; relancer reprend ce qui manque.

Les **qualités proposées sont celles réellement disponibles pour le titre** (lues dans les données du site et l'URL) : la liste des lecteurs affiche `lecteur · qualité · langue`, classée meilleure d'abord. Il n'y a donc pas de menu de « plafond » à choisir — tu prends directement ce qui existe. `--quality 720|1080|1440|2160|best` (ou le réglage `9`) reste disponible comme plafond facultatif (défaut 1080p), surtout utile pour les lecteurs gérés par yt-dlp ; une source en **fichier direct** (un seul `.mp4`) garde la résolution de son fichier quoi qu'il arrive.

## Organisation pour Plex

Le dossier choisi est le **parent** de deux bibliothèques :

```
<dossier>/Films/Inception (2010)/Inception (2010).mp4
<dossier>/Séries/Chernobyl (2019)/Season 01/Chernobyl (2019) - S01E03 - Open Wide, O Earth.mp4
```

Créez une bibliothèque Plex **Films** (agent « Films ») sur `<dossier>/Films` et une bibliothèque **Séries TV** sur `<dossier>/Séries`.

## Options (`python main.py films ...`)

| Option | Rôle |
| --- | --- |
| `--search "<titre>"` | recherche directe |
| `--kind film\|serie` | limite la recherche aux films ou aux séries (défaut : les deux) |
| `--lang vf\|vostfr` | langue : **VF** (nakios / zone) ou **VOSTFR / VOST** (moviepluto). Défaut : demandé (ou le réglage « langue par défaut ») |
| `--url <URL>` | film / série directement (moviepluto `.../watch/<slug>/<id>[/<saison>/<épisode>]`, nakios `.../series/<id>`, `.../film/<id>` ou zone `.../?p=film&id=<id>-<slug>`) |
| `--subtitles fr,vo` | sous-titres VOST en sidecar : `fr,vo` (défaut), `fr`, `vo`, `off`, ou des codes (ex. `fr,en`). Mémorisé |
| `--sub-fps 25` | recale les sous-titres VOST qui **dérivent** (synchro au début puis décalage qui grandit) : fréquence d'origine des sous-titres, en général `25` (PAL). Vide = aucun recalage. Mémorisé |
| `--moviepluto-server <serveur>` | lecteur moviepluto à utiliser pour le VOSTFR : nom de fruit (`BLUEBERRY`, `APRICOT`…) ou domaine (`vidzee`, `cinemaos`…). Vide = **Vidnest (défaut)**, `all` = tous les essayer. Mémorisé |
| `--moviepluto-site <URL>` | si moviepluto change de domaine (mémorisé) |
| `--tmdb-key "<clé>"` | clé API TMDB (gratuite, [themoviedb.org](https://www.themoviedb.org/settings/api)) pour la recherche VOSTFR moviepluto indépendamment de nakios (mémorisée en local, **jamais commitée**) |
| `--alldebrid-key "<clé>"` | clé API AllDebrid pour activer zone-telechargement (mémorisée en local, **jamais commitée**) |
| `--zone-site <URL>` | si zone-telechargement change de domaine (mémorisé) |
| `--season <N>` | saison(s) d'une série (ex. `1`, `1-3`, `all`) |
| `--episodes <N>` | épisode(s) (ex. `1-5`, `1,3,5`, `all`) |
| `--dest <chemin>` | dossier de destination sans poser la question |
| `--quality 720\|1080\|1440\|2160\|best` | qualité max (défaut 1080p, mémorisée) |
| `--threads <N>` | morceaux/connexions en parallèle (défaut 32, mémorisé) |
| `--site <URL>` | si le site change de domaine (mémorisé) |
| `--browser-visible` / `--no-browser` | navigateur de session visible / désactivé (voir ci-dessous) |
| `--cookie "<cookie>"` / `--user-agent "<ua>"` | session passée à la main (repli, mémorisés) — voir ci-dessous |
| `--profile-id <id>` | valeur de l'en-tête `x-profile-id` (mémorisée) |
| `--sources-path <gabarit>` | endpoint des lecteurs, ex. `/api/movie/{id}/sources` (mémorisé) |
| `--debug` | enregistre les réponses de l'API dans `./debug` |

### Session (Cloudflare) — automatique

Le site est derrière **Cloudflare** et son API n'ouvre qu'avec une **session** (le `credentials: include` du site). Le programme s'en occupe **tout seul** : au lancement, il ouvre un **navigateur headless** ([Playwright](https://playwright.dev)) qui passe Cloudflare, récupère les cookies (`cf_clearance`, `nk_verified`) et le User-Agent, les mémorise dans `config.json` (non versionné) et les **renouvelle automatiquement** à l'expiration. **Aucun cookie à coller.**

Playwright n'est à installer **qu'une fois** (le programme propose de le faire au premier lancement), sinon à la main :

```bash
.venv/bin/python -m pip install playwright && .venv/bin/python -m playwright install chromium
```

Si Cloudflare bloque le mode **invisible** (il détecte souvent le navigateur headless), le programme bascule tout seul, puis :

- **PC avec écran** : `--browser-visible` ouvre un vrai navigateur visible (passe le challenge bien plus souvent).
- **Serveur Linux sans écran** : il relance automatiquement un navigateur visible **dans un écran virtuel** si ces deux-là sont installés :
  ```bash
  sudo apt install xvfb && .venv/bin/python -m pip install pyvirtualdisplay
  ```
- `--no-browser` : désactive le navigateur automatique.

Si rien ne passe (API toujours franchie par le navigateur mais flux refusé), le navigateur **reste ouvert** et sert directement d'API le temps de la session.

**Repli manuel** (Playwright indisponible) : passe la session toi-même avec `--cookie "…" --user-agent "…"` (ou quand le programme le demande) — `F12 → Réseau` → une requête `/api/…` → en-tête `cookie` ; et `F12 → Console → navigator.userAgent`. Le `cf_clearance` est lié à ton IP + navigateur et expire ; c'est un secret, gardé en local, jamais commité.

### Serveur Plex en SSH (sans navigateur) → jeton de session

Un serveur headless (portable Linux auquel tu te connectes en SSH) n'a pas de navigateur pour franchir Cloudflare. Comme le `cf_clearance` est lié à l'**IP publique**, capture la session sur une **machine du même réseau qui a un navigateur** (ton PC fixe) et transfère-la :

1. **Sur le PC fixe** (même réseau que le serveur) :
   ```
   python main.py films --export-session          # (ou --export-session --browser-visible)
   ```
   Un navigateur s'ouvre, franchit Cloudflare, et le programme imprime une commande `--import-session <jeton>` (le jeton contient cookie, User-Agent, base d'API, profil).
2. **Sur le serveur** (SSH), colle la commande affichée :
   ```
   python main.py films --import-session <jeton>
   ```
   Le serveur mémorise la session et vérifie que l'API répond. Ensuite, télécharge normalement — ajoute `--no-browser` pour qu'il n'essaie jamais d'ouvrir un navigateur :
   ```
   ./start.sh films --no-browser
   ```

Le cookie expire au bout de quelques jours (ou si ton IP publique change) : refais l'étape 1 + 2 avec un jeton frais. Le jeton est un secret (il contient ta session) — transfère-le par ton SSH, ne le partage pas.

> Alternative sans jeton : `ssh -X` avec un serveur X sur le PC fixe (VcXsrv sous Windows, XQuartz sous macOS) affiche le navigateur de `--browser-visible` sur ton écran à travers le SSH.

#### Recommandé : télécharger le soir depuis le PC fixe (éteint la journée)

Workflow typique : le **portable** (serveur Plex) reste allumé, mais tu ne télécharges que le **soir**, en SSH depuis ton **PC fixe** (éteint la journée, rallumé le soir). Comme le PC fixe a un écran, c'est lui qui capture la session (Cloudflare se résout tout seul une fois le profil amorcé) et la **pousse** au portable ; le portable n'a besoin d'**aucun navigateur**.

**Prérequis (une fois) :** une **clé SSH** du PC fixe vers le portable (`ssh-keygen` puis `ssh-copy-id user@portable`, ou l'équivalent Windows), pour que le `--push` soit non interactif.

**Amorçage (une seule fois), sur le PC fixe :**
```powershell
.\start.ps1 films --export-session --browser-visible --push user@portable
```
→ une fenêtre s'ouvre sur ton écran, tu passes Cloudflare (+ une recherche) ; la session est capturée et poussée sur le portable. Le profil du PC fixe est désormais amorcé.

**Chaque soir**, deux commandes sur le PC fixe (allumé) :
```powershell
.\start.ps1 films --export-session --push user@portable   # session fraîche -> portable (sans fenêtre, grâce au profil)
ssh user@portable "cd ~/code/NBA-Downloader && ./start.sh films --no-browser"   # recherche & télécharge
```

**Pour l'oublier :** fais la 1re commande **automatiquement au démarrage du PC fixe** (ainsi, quand tu le rallumes le soir, le portable a déjà une session fraîche) :
```
schtasks /create /tn "nakios-session" /sc ONLOGON ^
  /tr "C:\code\NBA-Downloader\.venv\Scripts\python.exe C:\code\NBA-Downloader\main.py films --export-session --push user@portable"
```

PC fixe éteint la journée = aucun souci (tu ne télécharges pas à ce moment-là). S'il se rallume et que Cloudflare redemande une vérification, la fenêtre réapparaît (tu as un écran) : tu cliques, c'est reparti. Le cookie est lié à ton **IP publique** : PC fixe et portable doivent être sur le **même réseau**.

#### Alternative : serveur 100 % autonome (téléchargements planifiés 24/7)

Si tu veux que le **portable télécharge seul** (sans PC fixe du tout, p. ex. à heure fixe), c'est lui qui porte le navigateur, en headless + écran virtuel, avec un profil amorcé une fois :
```bash
# sur le portable, une fois :
sudo apt install xvfb
.venv/bin/python -m pip install playwright pyvirtualdisplay && .venv/bin/python -m playwright install chromium
# amorçage une fois (voir le navigateur) : ssh -X user@portable puis ./start.sh films --browser-visible
# entretien (cron) :
0 */6 * * * cd ~/code/NBA-Downloader && ./start.sh films --refresh-session >> ~/nakios-refresh.log 2>&1
```
Profil + config sur le disque du portable → **survivent au redémarrage**, le cron repart au boot.

Options utiles : `--out fichier` (écrit le jeton au lieu de l'afficher / le pousser), `--profile-dir CHEMIN`, `--no-profile`.

### Deuxième site : zone-telechargement (meilleure qualité) + AllDebrid

zone-telechargement est un site de **téléchargement direct** : pas de streaming, mais des fichiers de **bien meilleure qualité** (BluRay, 4K, REMUX). Ses liens pointent vers des hébergeurs (1fichier, Uptobox, Rapidgator, Turbobit…) protégés par **dl-protect**. Pour les récupérer à pleine vitesse, il faut un **débrideur** : [AllDebrid](https://alldebrid.com) (compte requis, essai ou abonnement).

**Activation** (une fois, en local — la clé n'est jamais écrite dans le dépôt) :

```bash
python main.py films --alldebrid-key "VOTRE_CLÉ_ALLDEBRID"
# → "Clé AllDebrid enregistrée ✅ (compte : <pseudo>)." confirme qu'elle est valide
```

La clé est stockée dans `config.json` (non versionné), comme le cookie Cloudflare. Trouve-la sur AllDebrid → **Mon compte → Clés API / applications**.

Ensuite, une recherche interroge automatiquement **les deux sites**. Pour un film trouvé sur zone-telechargement, toutes les **versions/qualités** de la page (et sa section « Qualités également disponibles ») sont proposées, meilleure d'abord ; le programme déplie le lien dl-protect via AllDebrid, télécharge le fichier direct en multi-connexions et le range comme les autres (`<dossier>/Films/Titre (Année)/…`). L'extension réelle du fichier est conservée (souvent `.mkv` en 4K) et le faststart Plex est appliqué aux `.mp4`.

Notes :

- **Films seulement** côté zone-telechargement pour l'instant (les séries passent par Nakios).
- Le **plafond `--quality`** ne s'applique pas à ces fichiers : on récupère exactement la version choisie (donc choisis la qualité dans la liste). En mode non-interactif, c'est la meilleure qui est prise.
- Si un fichier est une **archive multi-parties** (`.rar`, `.001`…), il est récupéré tel quel : la décompression automatique n'est pas encore gérée.
- `--zone-site <URL>` si le domaine du site change.

### VOSTFR / VOST via moviepluto

Choisis **VOSTFR / VOST** au lancement (`2` dans le menu, ou `--lang vostfr`) : la source devient **moviepluto**.

**Chercher par titre (métadonnées TMDB).** moviepluto indexe par id TMDB. Pour chercher/lister saisons et épisodes, trois cas :

1. **Clé TMDB (recommandé, indépendant de nakios)** — crée une clé gratuite sur [themoviedb.org → Paramètres → API](https://www.themoviedb.org/settings/api) (clé « v3 auth »), puis `python main.py films --tmdb-key "TA_CLÉ"` (ou `Réglages → 12`). La recherche VOSTFR marche alors seule, même si nakios est hors service.
2. **Session nakios encore valide** — si tu l'as déjà, elle sert de repli pour la recherche (aucun navigateur n'est lancé en VOSTFR).
3. **Sans l'un ni l'autre** — colle directement une **URL moviepluto** (`.../watch/<slug>/<id>`, ou `.../watch/<slug>/<id>/<saison>/<épisode>` pour un épisode précis) : l'id TMDB y est, aucune recherche nécessaire.

> ⚠️ `nakios.rent` change souvent de domaine (ou tombe) : si la recherche échoue avec « host introuvable », la clé TMDB (cas 1) est la solution la plus fiable pour le VOSTFR.

**Choisir le bon lecteur (serveur).** moviepluto renvoie vers une quinzaine de lecteurs ; tous n'ont pas le titre, ni du VOSTFR, ni un flux extractible. Repère celui qui marche :

1. Ouvre le titre sur [moviepluto.cc](https://moviepluto.cc) et lance la lecture.
2. Essaie les **serveurs** (noms de fruits) jusqu'à en trouver un qui joue bien **en VOSTFR**.
3. Fige-le : `4. Réglages → 13` (ou `--moviepluto-server`), par **nom de fruit** (`BLUEBERRY`, `APRICOT`, `AVOCADO`…) ou par **domaine** (`vidzee`, `cinemaos`, `vidup`…). Correspondances : APPLE→videasy, APRICOT→cinemaos, BANANA→filmu, BLUEBERRY→vidzee, PLUM→vidnest, AVOCADO→vidup.

Par défaut (aucun réglage), c'est **Vidnest** qui est utilisé — **un seul lecteur, donc pas d'étape de choix**. Mets `all` pour essayer les 14 serveurs dans l'ordre (utile si Vidnest n'a pas un titre).

Pour cibler le lecteur au plus juste, tu peux aussi copier, dans `F12 → Réseau`, l'URL du lecteur (iframe) ou du flux `.m3u8` pendant la lecture.

**Comment l'extraction marche (important).** Ces lecteurs sont des players JavaScript obfusqués : yt-dlp ne sait pas les lire (`Unsupported URL`). Le programme ouvre donc chaque lecteur dans un **vrai navigateur ([Playwright](https://playwright.dev), déjà requis)**, le laisse démarrer, et **capture le flux `.m3u8` (et les pistes de sous-titres)** qui passent sur le réseau, puis télécharge ce flux. Conséquences :

- **Playwright doit être installé** (le programme le propose au besoin) : `pip install playwright && playwright install chromium`.
- Si un lecteur ne démarre pas en mode invisible, relance avec **`--browser-visible`** (fenêtre visible, passe mieux les protections).
- **DNS** : si tu vois `Failed to resolve 'vidlink.pro'` / `'player.vidlove.cc'`, ton DNS/FAI bloque ces domaines. Passe ton DNS sur **1.1.1.1** (Cloudflare) ou **8.8.8.8** (Google) pour débloquer ces lecteurs — sinon ils échoueront aussi dans ton propre navigateur.
- Épingle le lecteur qui marche (`Réglages → 13`) pour éviter d'essayer les 14 à chaque fois.

**Sous-titres (sidecar Plex).** Par défaut, le **français** et la **VO** (langue originale, souvent l'anglais) sont téléchargés en fichiers à côté de la vidéo :

```
Films/Inception (2010)/Inception (2010).fr.srt
Films/Inception (2010)/Inception (2010).en.srt
```

Plex (comme Jellyfin / Kodi) les détecte automatiquement et les propose comme pistes **activables/désactivables** dans le lecteur. Les `.vtt` sont convertis en `.srt`. Règle ça avec `--subtitles` ou `4. Réglages → 14` : `fr,vo` (défaut), `fr`, `vo`, `off`, ou des codes séparés par virgule (ex. `fr,en`). La récupération des sous-titres est **best-effort** : elle dépend du lecteur (certains n'en exposent pas).

**Sous-titres qui dérivent (synchro au début, décalage qui grandit).** C'est une désynchro de **fréquence d'images** : les sous-titres viennent d'une source 25 fps (PAL) alors que la vidéo est en 23,976 fps. Le « décalage » de Plex ne corrige qu'un offset fixe, pas une dérive. Utilise **`--sub-fps 25`** (ou `4. Réglages → 15`) : les temps sont réétirés sur la vraie fréquence de la vidéo. Pour un épisode déjà pris avec des sous-titres décalés, supprime-le et retélécharge-le une fois `--sub-fps 25` réglé.

> moviepluto, comme nakios, est une façade vers des lecteurs tiers qui changent souvent : si un serveur cesse de fonctionner, essaies-en un autre et fige-le.

### Si « aucun lecteur trouvé »

La **recherche**, les **détails** et la **liste des saisons/épisodes** suivent l'API TMDB (trouvées automatiquement). En revanche, l'endpoint qui renvoie les **lecteurs vidéo** est propre au site : plusieurs chemins courants sont essayés, mais s'ils échouent, indiquez le bon :

1. Ouvrez un film / un épisode sur le site, `F12 → onglet Réseau`, lancez la **lecture**.
2. Repérez la requête `/api/...` dont la réponse contient les lecteurs (URL `voe` / `uqload` / `filemoon`… ou un `.m3u8` / `.mp4`).
3. `4. Réglages` → `10` (ou `--sources-path`), en remplaçant l'id par `{id}` (et, pour les séries, la saison / l'épisode par `{season}` / `{episode}`). Ex. `/api/movie/{id}/sources`, `/api/tv/{id}/season/{season}/episode/{episode}/sources`.

(Si c'est la **recherche** elle-même qui échoue avec « cookie de session requis », voir « Cookie de session » ci-dessus.) `--debug` enregistre les réponses dans `./debug` pour trouver le bon chemin.


---

<div align="center"> 

# Anime Downloader
  
<img src="https://img.shields.io/badge/Python-3.6+-blue.svg?style=for-the-badge&logo=python" alt="Python Version">
<img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux_(mostly_windows)-lightgrey.svg?style=for-the-badge" alt="Platform">
<img src="https://img.shields.io/badge/License-GPL_3-green.svg?style=for-the-badge" alt="License">
 
**A powerful, beautiful and simple CLI tool to download anime episodes from Anime-Sama & Nakanime. (More coming)**

(✨53 STARS✨! Thanks!) 

*Questions? Unworking URLs? Open an issue, will be added fastly (hopefully)*

It also works on unreleased episodes! (Where it says 'This content does not exist.' - sometimes it still exists.)

### 🌟 Star this repo if it helped you!

Looking for projects to do! Feel free to request in issues!

![Website Support](https://img.shields.io/badge/Website%20Support-100%25-brightgreen)

## ✨ Features

### Supports videos/scans

<table>
<tr>
<td width="50%">

###  **Smart & Intuitive**
-  **Beautiful CLI Interface** with colors and emojis
-  **Auto URL Validation** with helpful error messages
-  **Built-in Tutorial** for first-time users
-  **Multi-threaded Downloads** for blazing fast performance
-  **Automatic Fallback** to next player if download fails

</td>
<td width="50%">

###  **Powerful & Reliable**  
-  **Multiple Player Support** with smart fallback chain
-  **12 Video Sources** supported (SendVid, Sibnet, VOE, Filemoon, LuluStream, Vidzy, Uqload, Vidmoly and more)
-  **Real-time Progress** with download speeds
-  **Robust Error Handling** with retry logic
-  **Multiple Episode Selection** with thread support
-  **FFmpeg support** - choose between 2 converters

</td>
</tr>
</table>

---

## Quick Start
</div>

### 📋 Prerequisites

<details>
<summary> <strong> <align="center">Python Requirements</strong></summary>

Make sure you have **Python 3.6+** installed:

```bash
# Check Python version
python --version

# Install required packages
pip install requests beautifulsoup4 tqdm
```

**Required Libraries:**
- `requests` - HTTP requests handling
- `beautifulsoup4` - HTML parsing
- `tqdm` - Progress bar display

</details>


### Installation & Usage

```bash
# 1. Clone the repository.
git clone https://github.com/SertraFurr/Anime-Downloader.git

# 2. Navigate into the project directory.
cd Anime-Downloader

# 3. Run it.
python3 main.py

# Or use the CLI arguments.
python3 main.py anime --help
```

---

## CLI Arguments & Usage

You can use the script entirely from the command line without interactive prompts.

| Argument | Description | Example | Default |
| :--- | :--- | :--- | :--- |
| `--search` | Search for an anime by name | `--search "naruto"` | `None` |
| `--url` | Direct URL to anime season/page | `--url "https://..."` | `None` |
| `--episodes` | Select episodes to download | `--episodes "1,2"` | `None` |
| `--player` | Select specific player (fuzzy match) | `--player "Sibnet"` | `None` |
| `--dest` | Base download directory (auto-creates folders) | `--dest "C:/X"` | `Config Folder` |
| `--threads` | Enable threaded episode downloads | `--threads` | `False` |
| `--fast` | Enable multi-threaded .ts download (10x faster) | `--fast` | `False` |
| `--mp4` | Auto-convert .ts to .mp4 | `--mp4` | `False` |
| `--tool` | Select conversion tool (av/ffmpeg) | `--tool av` | `av` |
| `--latest` | Download only the latest episode | `--latest` | `False` |
| `--no-mal` | Disable MyAnimeList research | `--no-mal` | `False` |


### User Examples

**1. Search and Download Interactively:**
```bash
python main.py anime --search "roshidere"
```

**2. Download Specific Episodes from URL (Fast Mode):**
```bash
python main.py anime --url "https://anime-sama.tv/catalogue/roshidere/saison1/vostfr/" --episodes "1,2" --fast --mp4
```

**3. Download ALL episodes from a specific player:**
```bash
python main.py anime --search "one piece" --player "Sibnet" --episodes "all" --threads
```

---

<div align="center">


## Complete Interactive Usage Guide


<h3>Three Simple Steps</h3>


<table>
<tr>
<td width="33%" align="center">

###  Find Anime
<img src="https://img.shields.io/badge/Step-1-blue?style=for-the-badge">

Visit **[Anime-Sama](https://anime-sama.fr/catalogue/)** or **[Nakanime](https://nakanime.tv/)**

- Search your anime  
- Select season & language  
-  Copy the complete URL

</td>
<td width="33%" align="center">

### Run Script  
<img src="https://img.shields.io/badge/Step-2-green?style=for-the-badge">

Launch the downloader

- Paste the URL  
- Choose player & episode  
- Set download folder

</td>
<td width="33%" align="center">

### Enjoy!
<img src="https://img.shields.io/badge/Step-3-purple?style=for-the-badge">

Watch the magic happen

- Auto-download starts  
- Real-time progress  
- Episode ready to watch!

</td>
</tr>
</table>

</div>

<details>
<summary>🔗 Example URLs</summary>

**Anime-Sama - Works**
```
- https://anime-sama.fr/catalogue/roshidere/saison1/vostfr/
- https://anime-sama.fr/catalogue/demon-slayer/saison1/vf/
- https://anime-sama.fr/catalogue/attack-on-titan/saison3/vostfr/
- https://anime-sama.fr/catalogue/one-piece/saison1/vostfr/
```

**Nakanime - Works**
```
- https://nakanime.tv/anime/roshidere/
- https://nakanime.tv/anime/demon-slayer/
```

**Won't work**
```
- https://anime-sama.fr/catalogue/roshidere/
- https://anime-sama.fr/
```
</details>


## 🛠️ Video Source Support

> **⚠️ Threaded mode** is only suitable for strong Wi-Fi connections that won't crash when handling multiple simultaneous downloads.

| Platform | Status | Type | Notes |
|:--------:|:------:|:----:|:------|
| 📹 **SendVid** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | Direct MP4 | Primary recommended source |
| 🎬 **Sibnet** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | Direct MP4 | Reliable backup source |
| 🎬 **VOE** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Fast with `--fast` flag |
| 🎬 **Filemoon** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Fast with `--fast` flag |
| 🎬 **LuluStream / Luluvdo** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Token freshly resolved at download time |
| 🎬 **Vidzy** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | XOR-decrypted stream |
| 🎬 **Uqload** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | JS-unpacked stream |
| 🎬 **Vidmoly** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | SLOW without `--fast`. Very fast with it |
| 🎬 **Vidzy.live** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Alias for Vidzy |
| 🎬 **Embed4Me** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Download .ts then convert to mp4 |
| 🎬 **AnsEmbed** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Download .ts then convert to mp4 |
| 🎬 **OneUpload** | ![Working](https://img.shields.io/badge/Status-✅_Working-brightgreen) | HLS (.ts→mp4) | Download .ts then convert to mp4 |
| 🎬 **MovearnPre** | ![Inconsistent](https://img.shields.io/badge/Status-➖_Inconsistent-orange) | HLS (.ts→mp4) | Download .ts then convert to mp4. INCONSISTENT |
| 🎬 **SmoothPre** | ![Inconsistent](https://img.shields.io/badge/Status-➖_Inconsistent-orange) | HLS (.ts→mp4) | Download .ts then convert to mp4. INCONSISTENT |
| 🎬 **Mivalyo** | ![Inconsistent](https://img.shields.io/badge/Status-➖_Inconsistent-orange) | HLS (.ts→mp4) | Download .ts then convert to mp4. INCONSISTENT |
| 🎬 **Dingtezuni** | ![Inconsistent](https://img.shields.io/badge/Status-➖_Inconsistent-orange) | HLS (.ts→mp4) | Download .ts then convert to mp4. INCONSISTENT |
| 🚫 **MYVI** | ![Deprecated](https://img.shields.io/badge/Status-❌_Deprecated-red) | - | Malicious - only redirects to ads |
| 🚫 **Minochinos** | ![Unsupported](https://img.shields.io/badge/Status-❌_Unsupported-red) | - | Useless to implement |
| 🤔 **VK.com** | ![Unsupported](https://img.shields.io/badge/Status-❌_Unsupported-red) | - | Could try, but no working URLs found |

---


## Screenshots

<details>
<summary>🖼️ <strong>View CLI Interface Screenshots</strong></summary>

###  Main Interface
```
╔══════════════════════════════════════════════════════════════╗
║                    ANIME VIDEO DOWNLOADER                    ║
║                       Enhanced CLI v2.0                      ║
╚══════════════════════════════════════════════════════════════╝

📺 Download anime episodes from Anime-Sama & Nakanime!
```

###  Player Selection
```
🎮 SELECT PLAYER
─────────────────────────────────────────────────────────────────
  1. Player 1 (12/15 working episodes)
  2. Player 2 (8/15 working episodes)  
  3. Player 3 (15/15 working episodes)

Enter player number (1-3) or type player name:
```

###  Download Progress
```
⬇️ DOWNLOADING
─────────────────────────────────────────────────────────────────
📥 roshidere_episode_1.mp4: 100%|████████| 145M/145M [02:15<00:00, 1.07MB/s]
✅ Download completed successfully!
```

</details>

---


## ⚙️ Configuration



<details>
<summary> <strong>Customization Options</strong></summary>


### Default Settings

**Download Directory**: `./videos/`

**Video Format**: `.mp4`

**Naming Convention**: `{anime_name}_episode_{number}.mp4`


###  Color Themes
The script uses a beautiful color scheme:

🔵 **Info**: Cyan messages

✅ **Success**: Green confirmations  

⚠️ **Warning**: Yellow alerts

❌ **Error**: Red error messages

💜 **Headers**: Purple titles


</details>

---

## 🤝 Contributing

We welcome contributions! Here's how you can help:

[![Issues](https://img.shields.io/badge/Issues-Welcome-blue?style=for-the-badge)](https://github.com/sertrafurr/Anime-Downloader/issues)
[![Pull Requests](https://img.shields.io/badge/PRs-Welcome-green?style=for-the-badge)](https://github.com/sertrafurr/Anime-Downloader/pulls)
[![Discussions](https://img.shields.io/badge/Discussions-Join-purple?style=for-the-badge)](https://github.com/sertrafurr/Anime-Downloader/discussions)


### 🐛 Found a Bug?
 Check existing [issues](https://github.com/sertrafurr/Anime-Downloader/issues)
 Create a new issue with:
   📝 Clear description
   🔄 Steps to reproduce
   💻 System information

### 💡 Feature Request?
 Open a [discussion](https://github.com/sertrafurr/Anime-Downloader/discussions)
 Explain your idea
 Community feedback welcome!


---


## 📄 License

This project is licensed under the **GPL v3 License**

[![License: GPL](https://img.shields.io/badge/License-GPL_V3-yellow.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)

*Feel free to use, modify, and distribute!*


---


## ⚠️ Disclaimer

**📢 Important Notice**

 🎯 This tool is for **educational purposes** only

 📺 Respect **copyright laws** in your jurisdiction  

---


## 🙏 Acknowledgments

<img src="https://img.shields.io/badge/Made_with-❤️-red?style=for-the-badge">

---

### 🌟 Star this repo if it helped you!

[![Stars](https://img.shields.io/github/stars/sertrafurr/anime-downloader?style=for-the-badge&logo=github)](https://github.com/sertrafurr/anime-downloader/stargazers)

You wish for something/a service to get removed/added, open an issue.
