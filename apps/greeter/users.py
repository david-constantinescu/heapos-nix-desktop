"""Who can sign in, and the words the login screen shows."""
import datetime

NOT_A_LOGIN = ("/sbin/nologin", "/usr/sbin/nologin", "/bin/false", "/usr/bin/false", "/run/current-system/sw/bin/nologin")


def login_users(passwd_text, first=1000, last=60000):
    """[(username, full name)] of the accounts a person signs in with, in id order."""
    found = []
    for line in passwd_text.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        name, uid, comment, shell = fields[0], int(fields[2]), fields[4], fields[6].strip()
        if first <= uid < last and shell and shell not in NOT_A_LOGIN and not shell.endswith("/nologin"):
            found.append((uid, name, comment.split(",")[0].strip() or name))
    return [(name, full) for _uid, name, full in sorted(found)]


def clock_words(now=None, twenty_four=False):
    """('9:41', 'Friday, December 18') as on a Mac's lock screen."""
    now = now or datetime.datetime.now()
    if twenty_four:
        time = "%d:%02d" % (now.hour, now.minute)
    else:
        time = "%d:%02d" % (now.hour % 12 or 12, now.minute)
    return time, "%s, %s %d" % (now.strftime("%A"), now.strftime("%B"), now.day)


def initial(full_name):
    for character in full_name:
        if character.isalnum():
            return character.upper()
    return "?"
