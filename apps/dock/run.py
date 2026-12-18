"""Running other programs without ever making the bar wait for them."""
from gi.repository import Gio, GLib


def command(argv, done=None, text=None):
    """Run argv without freezing the dock; done(ok, stdout, stderr)."""
    try:
        process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
                                     | Gio.SubprocessFlags.STDERR_PIPE)
    except GLib.Error as error:
        if done:
            done(False, "", error.message)
        return

    def finished(source, result):
        try:
            _ok, out, err = source.communicate_utf8_finish(result)
        except GLib.Error as error:
            out, err = "", error.message
        if done:
            done(source.get_successful(), out or "", err or "")

    process.communicate_utf8_async(text or "", None, finished)


class Follow:
    """Run a program that prints a line when something changes, and call changed() for the lines that matter."""

    def __init__(self, argv, matters, changed):
        self.argv, self.matters, self.changed = argv, matters, changed
        self.pending = None
        self._start()

    def _start(self):
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.setenv("LC_ALL", "C.UTF-8", True)  # the lines are read by us, not by people
        try:
            self.process = launcher.spawnv(self.argv)
        except GLib.Error:
            return False  # not on this computer: the slow round still looks
        self.lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
        self._next()
        return False

    def _next(self):
        self.lines.read_line_async(GLib.PRIORITY_DEFAULT_IDLE, None, self._line)

    def _line(self, stream, result):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if line is None:  # it ended, for instance with the sound server: try again shortly
            GLib.timeout_add_seconds(10, self._start)
            return
        if self.matters(line) and self.pending is None:
            self.pending = GLib.timeout_add(200, self._fire)  # changes come in bursts
        self._next()

    def _fire(self):
        self.pending = None
        self.changed()
        return False
