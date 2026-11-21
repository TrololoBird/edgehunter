#!/usr/bin/env bash
# Everything after install.sh in one go (run as root on the VPS):   bash /opt/edgehunter/deploy/setup_server.sh
#  - the latest code of the checked-out branch, core packages pinned by constraints.txt (the versions the bot runs with)
#  - the dashboard public over HTTPS (deploy/web_access.sh)
#  - config.local.toml: [web] open_browser = false (local settings only;
#    BingX credentials belong in /etc/edgehunter.env)
#  - a fresh installation starts with empty v2 journals and scanner state;
#    this script does not migrate or purge old runtime files
#  - the service started (and restarted when it already ran)
set -euo pipefail
APP=/opt/edgehunter
cd "$APP"

git config --global --add safe.directory "$APP"     # the tree belongs to the edgehunter user
git pull --ff-only
sudo -u edgehunter "$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.txt" -c "$APP/constraints.txt"

CFG="$APP/config.local.toml"
touch "$CFG"
if grep -q '^\[web\]' "$CFG"; then
  grep -q '^open_browser' "$CFG" || sed -i '/^\[web\]/a open_browser = false' "$CFG"
else
  printf '\n[web]\nopen_browser = false\n' >> "$CFG"
fi

bash "$APP/deploy/web_access.sh"

# Keep the weekly dependency report in sync with the checked-out release. It
# filters out ccxt's transitive pins and upgrades that violate constraints.txt.
install -o root -g root -m 755 "$APP/deploy/edgehunter-deps-check.sh" /usr/local/bin/edgehunter-deps-check.sh

chown -R edgehunter:edgehunter "$APP"
systemctl restart edgehunter-bot
sleep 20
systemctl --no-pager --lines=15 status edgehunter-bot || true
echo
echo "Log: journalctl -u edgehunter-bot -f   (Ctrl+C leaves the log, the bot keeps running)"
