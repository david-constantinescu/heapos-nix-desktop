"""heap-launcher-daemon: the resident search panel.

  (no option)          start and show the panel (or show the running one)
  --daemon             start hidden, ready for the first key press
  --index HOME OUTPUT  rebuild the file list (run in the background, low priority)
"""
import sys


def main(argv):
    if argv[:1] == ["--index"] and len(argv) == 3:
        from heaplauncher import files
        return files.build(argv[1], argv[2])
    from heaplauncher import ui  # loads GTK, so only when a panel is needed
    return ui.run(show="--daemon" not in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
