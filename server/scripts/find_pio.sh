# Sourced by install.sh and publish_firmware.sh (zsh). Sets PIO to a PlatformIO new enough for this firmware (the ESP32
# platform needs Core 6.2.0; Homebrew's can be older), or leaves it empty. PIO_OLD names one that was too old.
autoload -Uz is-at-least
PIO= PIO_OLD=
for c in $HOME/.local/bin/pio ${commands[pio]-} /opt/homebrew/bin/pio /usr/local/bin/pio; do
  [[ -x $c ]] || continue
  v=$($c --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1) || continue
  if is-at-least 6.2.0 $v; then PIO=$c; break; fi
  PIO_OLD="$c is $v"
done
