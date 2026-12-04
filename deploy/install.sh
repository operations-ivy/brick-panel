#!/bin/sh
# Set up the neon panel on brick1982. Run on brick1982 itself, from the git
# clone at ~/brick-panel. It installs and doesn't switch: LCARS stays on until
# deploy/panel-select neon. After that, brick-panel-deploy.timer keeps the
# panel up to date from GitHub. Rerun after a change under deploy/.
set -eu
here=$(cd "$(dirname "$0")" && pwd)

# All from Debian (no venv on the Pi): cage is the compositor, wlr-randr turns
# the panel, grim takes screenshots for checking it over ssh.
sudo apt-get install -y --no-install-recommends cage chromium wlr-randr grim \
    python3-yaml python3-pytest

# The notification bus (brick_panel/bus.py): Kafka's client from Debian, and
# brick-observe's notify (the events' schema) at a pinned tag, without its
# other dependencies (structlog is the one notify needs). Then
# deploy/kafka-credentials, on the laptop, for the password and the CA.
sudo apt-get install -y --no-install-recommends python3-confluent-kafka python3-structlog
brick_observe=v0.3.0
if [ "$(python3 -c 'import brick_observe; print("v" + brick_observe.__version__)' 2>/dev/null)" != "$brick_observe" ]; then
    python3 -m pip install --user --break-system-packages --no-deps --quiet \
        "git+https://github.com/operations-ivy/brick-observe.git@$brick_observe"
fi

# The office lamp over this Pi's own Bluetooth (brick_panel/lamp.py): HueBLE,
# the library Home Assistant's Hue BLE integration uses, and the bleak it
# needs (newer than Debian's 0.22), pinned as a set, without pip resolving.
hueble="HueBLE==2.4.1 bleak==3.1.0 bleak-retry-connector==4.7.1 bluetooth-adapters==2.4.0 dbus-fast==5.2.0 construct==2.10.70 aiooui==0.1.11 uart-devices==0.1.1 usb-devices==0.5.1"
if [ "$(python3 -c 'import importlib.metadata as m; print(m.version("HueBLE"))' 2>/dev/null)" != "2.4.1" ]; then
    # shellcheck disable=SC2086 # one word per package
    python3 -m pip install --user --break-system-packages --no-deps --quiet $hueble
fi

mkdir -p ~/.config/brick-panel ~/.config/systemd/user
if [ ! -f ~/.config/brick-panel/settings.yaml ]; then
    install -m 600 /dev/null ~/.config/brick-panel/settings.yaml
    echo "# This panel's own settings, merged over brick_panel/defaults.yaml." >~/.config/brick-panel/settings.yaml
fi
cp "$here/brick-panel-deploy.service" "$here/brick-panel-deploy.timer" ~/.config/systemd/user/

sudo cp "$here/90-backlight.rules" /etc/udev/rules.d/
sudo udevadm trigger --subsystem-match=backlight --action=add
sudo python3 "$here/blank-cursors" /usr/local/share/brick-panel/cursors/default
sudo cp "$here/brick-panel.service" "$here/brick-panel-kiosk.service" /etc/systemd/system/
sudo install -m 755 "$here/panel-select" /usr/local/bin/panel-select

sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
sudo systemctl daemon-reload
sudo systemctl set-default graphical.target
# Pick up a change to the units if the neon panel is the one in use.
sudo systemctl try-restart brick-panel.service brick-panel-kiosk.service
echo "brick-panel installed. Switch with: panel-select neon (back: panel-select lcars)"
