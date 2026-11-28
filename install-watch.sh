#!/usr/bin/env bash
# Installe le passage automatique « nba-watch » toutes les heures pile, de
# HEURE_DEBUT (8 h) à 23 h (timer systemd), qui télécharge les nouveaux
# matchs des équipes suivies. Une équipe dont le match du jour a été trouvé
# n'est plus cherchée avant le lendemain.
#
#   ./install-watch.sh               installe / met à jour et active le timer
#   ./install-watch.sh --uninstall   l'arrête et le supprime
#   ./install-watch.sh --status      état du timer et prochains passages
#
# À lancer avec votre utilisateur habituel (pas root) : sudo est demandé
# pour écrire dans /etc/systemd/system. Le programme tourne ensuite avec
# votre utilisateur, depuis ce dossier. Log : logs/nba-watch.log

# Première recherche de la journée (heure pile), puis toutes les heures
# jusqu'à 23 h. Après un changement : relancer ./install-watch.sh
HEURE_DEBUT=8

set -e
cd "$(dirname "$0")"
DIR="$PWD"
NAME="nba-watch"
SERVICE="/etc/systemd/system/$NAME.service"
TIMER="/etc/systemd/system/$NAME.timer"
RUN_USER="${SUDO_USER:-$USER}"

if ! command -v systemctl >/dev/null 2>&1; then
    echo "systemd introuvable. Avec cron à la place (crontab -e), ajoutez :"
    echo "0 $HEURE_DEBUT-23 * * * $DIR/start.sh --no-tmux nba-watch >> $DIR/logs/nba-watch.log 2>&1"
    exit 1
fi

case "$1" in
    --uninstall)
        sudo systemctl disable --now "$NAME.timer" 2>/dev/null || true
        sudo rm -f "$SERVICE" "$TIMER"
        sudo systemctl daemon-reload
        echo "Timer $NAME supprimé (configuration et mémoire gardées : nba-watch.json, nba-watch-state.json)."
        exit 0 ;;
    --status)
        systemctl list-timers "$NAME.timer" --all
        echo
        systemctl status "$NAME.service" --no-pager || true
        exit 0 ;;
esac

if [ "$RUN_USER" = "root" ]; then
    echo "Lancez ce script avec votre utilisateur habituel (pas root) : ./install-watch.sh" >&2
    exit 1
fi

mkdir -p logs
chmod +x start.sh

# Environnement Python prêt (créé au premier lancement de start.sh) : évite
# que le premier passage automatique passe son temps à installer.
./start.sh --no-tmux nba-watch --list

if ! .venv/bin/python -c 'import json, sys; sys.exit(0 if json.load(open("nba-watch.json")).get("teams") else 1)' 2>/dev/null; then
    echo
    echo "⚠️  Aucune équipe suivie pour l'instant : ./start.sh --no-tmux nba-watch --add \"Knicks\""
fi

sudo tee "$SERVICE" >/dev/null <<EOF
[Unit]
Description=NBA-Downloader : nouveaux matchs des équipes suivies
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$RUN_USER
WorkingDirectory=$DIR
Environment=PYTHONUNBUFFERED=1
# Barres de progression : une ligne par minute au plus dans le log.
Environment=TQDM_MININTERVAL=60
ExecStart=$DIR/start.sh --no-tmux nba-watch
StandardOutput=append:$DIR/logs/nba-watch.log
StandardError=append:$DIR/logs/nba-watch.log
Nice=10
# Un match complet peut être long à télécharger.
TimeoutStartSec=8h
EOF

sudo tee "$TIMER" >/dev/null <<EOF
[Unit]
Description=NBA-Downloader : vérification toutes les heures pile, de ${HEURE_DEBUT} h à 23 h

[Timer]
OnCalendar=*-*-* ${HEURE_DEBUT}..23:00:00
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
echo "✅ Installé : un passage toutes les heures pile de ${HEURE_DEBUT} h à 23 h, avec l'utilisateur $RUN_USER."
echo "   (une équipe dont le match du jour est trouvé n'est plus cherchée avant le lendemain)"
echo "   Lancer un passage maintenant : sudo systemctl start $NAME.service"
echo "   Suivre le log               : tail -f $DIR/logs/nba-watch.log"
