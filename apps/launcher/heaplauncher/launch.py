"""Builds the command that carries out a chosen result."""
import shutil


class LaunchError(Exception):
    """A problem to show to the user as it is."""


def _escape(argument):
    # "uwsm app -t service" goes through systemd-run, which expands "$NAME" in arguments
    return argument.replace("$", "$$")


def through_uwsm(command, args=(), which=shutil.which):
    """Run as its own session service, with the session's clean environment."""
    uwsm = which("uwsm")
    if not uwsm:
        return [command, *args]
    return [uwsm, "app", "-t", "service", "--", command, *[_escape(a) for a in args]]


def _need(program, which):
    path = which(program)
    if not path:
        raise LaunchError(f"{program} is not installed.")
    return path


def command_for(result, handler=lambda kind, value: None, which=shutil.which, reveal=False):
    """(argv, is clipboard copy). handler(kind, value) names the default app's desktop entry."""
    data = result.data
    if result.kind == "calc":
        if "text" not in data:
            raise LaunchError("There is no answer to copy.")
        return [_need("wl-copy", which), "--", data["text"]], True
    if result.kind == "app":
        return through_uwsm(data["path"], which=which), False
    if result.kind in ("setting", "action"):
        program, *args = data["argv"]
        if data.get("direct"):
            return [_need(program, which), *args], False
        return through_uwsm(_need(program, which), args, which), False
    if result.kind in ("url", "web"):
        app = handler("url", data["url"])
        if app:
            return through_uwsm(app, [data["url"]], which), False
        return through_uwsm(_need("gio", which), ["open", data["url"]], which), False
    if result.kind in ("file", "folder"):
        path = data["path"]
        if reveal:
            return through_uwsm(_need("nautilus", which), ["--select", path], which), False
        if result.kind == "folder":
            return through_uwsm(_need("nautilus", which), [path], which), False
        app = handler("file", path)
        if not app:
            raise LaunchError("No app can open this kind of file. "
                              "Press Ctrl+Enter to see it in its folder.")
        return through_uwsm(app, [path], which), False
    raise LaunchError("This result cannot be opened.")
