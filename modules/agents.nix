# Claude Code and OpenCode get full control of the real desktop (a deliberate choice, for now)
{ config, pkgs, ... }: {
  programs.ydotool.enable = true;                 # mouse and keyboard input
  users.users.${config.heap.user}.extraGroups = [ "ydotool" ];
  environment.systemPackages = with pkgs; [ claude-code opencode grim slurp wtype wl-clipboard jq ];
}
