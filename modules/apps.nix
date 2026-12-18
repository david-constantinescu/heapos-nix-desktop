{ pkgs, ... }:
{
  programs.firefox = { enable = true; package = pkgs.firefox-devedition; };
  xdg.mime.defaultApplications = {
    "text/html" = "firefox-devedition.desktop";
    "x-scheme-handler/http" = "firefox-devedition.desktop";
    "x-scheme-handler/https" = "firefox-devedition.desktop";
    "application/pdf" = "org.gnome.Papers.desktop";
  };
  environment.systemPackages = with pkgs; [
    # open-source stand-ins for the Apple apps
    iotas               # Notes
    foliate             # Books
    errands             # Reminders
    gnome-calendar gnome-contacts geary
    loupe shotwell      # Preview (images), Photos
    papers              # Preview (PDF)
    gnome-calculator gnome-clocks gnome-maps gnome-weather
    gnome-sound-recorder snapshot rnote
    nautilus file-roller gnome-text-editor ptyxis
  ];
}
