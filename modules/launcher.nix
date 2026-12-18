# The search panel (Super+Space). A resident copy starts with the desktop session;
# the `heap-launcher` command only tells it to appear, so it opens at once.
{ pkgs, ... }:
let
  panel = (import ../lib/pyapp.nix { inherit pkgs; }) {
    name = "heap-launcher-daemon";
    src = ../apps/launcher;
    extraInputs = [ pkgs.gtk4-layer-shell ];
    runtimeDeps = with pkgs; [ glib wl-clipboard libnotify util-linux coreutils ];
    # loaded by ui.py itself before GTK, so no LD_PRELOAD reaches other programs
    wrapperArgs = [ "--set" "HEAP_LAYER_SHELL_LIB" "${pkgs.gtk4-layer-shell}/lib/libgtk4-layer-shell.so" ];
  };
  command = pkgs.writeShellApplication {
    name = "heap-launcher";
    runtimeInputs = [ pkgs.glib pkgs.systemd pkgs.libnotify ];
    text = ''
      call() {
        gdbus call --session --timeout 5 \
          --dest org.heapos.Launcher \
          --object-path /org/heapos/Launcher \
          --method org.gtk.Actions.Activate "$1" "@av []" "@a{sv} {}" >/dev/null 2>&1
      }
      action=''${1:-toggle}
      case "$action" in
        toggle | show | hide) ;;
        *) echo "usage: heap-launcher [toggle|show|hide]" >&2; exit 2 ;;
      esac
      if call "$action"; then exit 0; fi
      if [ "$action" = hide ]; then exit 0; fi
      # not running (first use, or it stopped): start it, then show it
      systemctl --user reset-failed heap-launcher.service 2>/dev/null || true
      if systemctl --user start heap-launcher.service && call show; then exit 0; fi
      notify-send "Search could not start" "Details: journalctl --user -u heap-launcher"
      exit 1
    '';
  };
in {
  environment.systemPackages = [ command panel ];

  systemd.user.services.heap-launcher = {
    description = "HeapOS search panel";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" ];
    # keep the PATH that uwsm gave the session; NixOS's short default would replace it
    enableDefaultPath = false;
    serviceConfig = {
      Type = "dbus";
      BusName = "org.heapos.Launcher";
      ExecStart = "${panel}/bin/heap-launcher-daemon --daemon";
      Restart = "on-failure";
      RestartSec = 2;
      Slice = "session.slice";
    };
  };
}
