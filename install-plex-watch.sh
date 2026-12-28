#!/usr/bin/env bash
# Installe le passage automatique « plex-watch » toutes les heures, qui
# télécharge les nouveautés de la watchlist Plex (via Movix, en VF, meilleure
# qualité). Mail à chaque téléchargement (réglage partagé avec nba-watch).
#
#   ./install-plex-watch.sh               installe / met à jour et active le timer
#   ./install-plex-watch.sh --uninstall   l'arrête et le supprime
#   ./install-plex-watch.sh --status      état du timer et prochains passages
#
# À lancer avec votre utilisateur habituel (pas root) : sudo est demandé pour
# écrire dans /etc/systemd/system. Le programme tourne ensuite avec votre
# utilisateur, depuis ce dossier. Log : logs/plex-watch.log
#
# Avant : réglez le token Plex et (si voulu) le mail :
#   ./start.sh --no-tmux plex-watch --plex-token "VOTRE_TOKEN"
#   ./start.sh --no-tmux plex-watch --setup-mail        (partagé avec nba-watch)
#   ./start.sh --no-tmux plex-watch --dry-run           (vérifie la lecture de la watchlist)

set -e
cd "$(dirname "$0")"
DIR="$PWD"
NAME="plex-watch"
SERVICE="/etc/systemd/system/$NAME.service"
TIMER="/etc/systemd/system/$NAME.timer"
RUN_USER="${SUDO_USER:-$USER}"

if ! command -v systemctl >/dev/null 2>&1; then
    echo "systemd introuvable. Avec cron à la place (crontab -e), ajoutez :"
    echo "0 * * * * $DIR/start.sh --no-tmux plex-watch >> $DIR/logs/plex-watch.log 2>&1"
    exit 1
fi

case "$1" in
    --uninstall)
        sudo systemctl disable --now "$NAME.timer" 2>/dev/null || true
        sudo rm -f "$SERVICE" "$TIMER"
        sudo systemctl daemon-reload
        echo "Timer $NAME supprimé (configuration et mémoire gardées : plex-watch.json, plex-watch-state.json)."
        exit 0 ;;
    --status)
        systemctl list-timers "$NAME.timer" --all
        echo
        systemctl status "$NAME.service" --no-pager || true
        exit 0 ;;
esac

if [ "$RUN_USER" = "root" ]; then
    echo "Lancez ce script avec votre utilisateur habituel (pas root) : ./install-plex-watch.sh" >&2
    exit 1
fi

mkdir -p logs
chmod +x start.sh

# Environnement Python prêt (créé au premier lancement de start.sh) : évite que
# le premier passage automatique passe son temps à installer.
./start.sh --no-tmux plex-watch --list || true

# Les séries de la watchlist utilisent un navigateur headless (Playwright).
if ! .venv/bin/python -c 'import playwright' 2>/dev/null; then
    echo
    echo "ℹ️  Pour les SÉRIES (lecteurs Movix sans extracteur), installez Playwright une fois :"
    echo "    .venv/bin/pip install playwright && .venv/bin/python -m playwright install chromium"
fi

if ! .venv/bin/python -c 'import json,sys; sys.exit(0 if json.load(open("plex-watch.json")).get("plex_token") else 1)' 2>/dev/null; then
    echo
    echo "⚠️  Aucun token Plex : ./start.sh --no-tmux plex-watch --plex-token \"VOTRE_TOKEN\""
fi

sudo tee "$SERVICE" >/dev/null <<EOF
[Unit]
Description=NBA-Downloader : nouveautés de la watchlist Plex
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$RUN_USER
WorkingDirectory=$DIR
Environment=PYTHONUNBUFFERED=1
# Barres de progression : une ligne par minute au plus dans le log.
Environment=TQDM_MININTERVAL=60
ExecStart=$DIR/start.sh --no-tmux plex-watch
StandardOutput=append:$DIR/logs/plex-watch.log
StandardError=append:$DIR/logs/plex-watch.log
Nice=10
# Une série entière peut être longue à télécharger.
TimeoutStartSec=12h
EOF

sudo tee "$TIMER" >/dev/null <<EOF
[Unit]
Description=NBA-Downloader : watchlist Plex, toutes les heures pile

[Timer]
OnCalendar=*-*-* *:00:00
AccuracySec=1s
# Serveur éteint à l'heure pile : le passage est fait au redémarrage.
Persistent=true

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now "$NAME.timer"
echo
systemctl list-timers "$NAME.timer" --all
echo
echo "✅ Installé : un passage toutes les heures pile, avec l'utilisateur $RUN_USER."
echo "   Lancer un passage maintenant : sudo systemctl start $NAME.service"
echo "   Suivre le log               : tail -f $DIR/logs/plex-watch.log"
