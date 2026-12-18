"""Runs changes one at a time on a background thread. No GTK here."""
import collections
import subprocess
import threading

import flatpak
import messages

LOG_LINES = 4000


class Step:
    def __init__(self, argv, label, elevated=False, fallback=None, check=None,
                 failure=None, required=True):
        self.argv = argv
        self.label = label          # shown while the step runs
        self.elevated = elevated    # argv goes through pkexec
        self.fallback = fallback    # pkexec command to try if permission is refused
        self.check = check          # lines -> error message or None, after success
        self.failure = failure      # put in front of the error message
        self.required = required    # if it fails, skip the remaining steps


class Job:
    def __init__(self, key, title, done_text, steps):
        self.key = key
        self.title = title
        self.done_text = done_text
        self.steps = steps
        self.state = "queued"       # queued, running, done, failed, cancelled
        self.status = "Waiting"
        self.fraction = None
        self.errors = []
        self.log = collections.deque(maxlen=LOG_LINES)

    @property
    def error(self):
        return "\n\n".join(self.errors)

    def log_text(self):
        # copy() is safe while the worker is still appending; iterating directly is not
        return "\n".join(self.log.copy())


def run_command(argv, on_line):
    """Exit status, or None if the program could not be started."""
    try:
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, errors="replace",
                                   env=flatpak.environment())
    except OSError as error:
        on_line(str(error))
        return None
    with process.stdout:
        for line in process.stdout:
            on_line(line.rstrip("\n"))
    return process.wait()


def execute(job, runner=run_command):
    """Run every step of a job and leave the outcome on the job."""
    for step in job.steps:
        code, lines, progress = _attempt(job, step.argv, step.label, runner)
        elevated = step.elevated
        if code not in (0, None) and step.fallback and messages.is_permission_error(lines):
            code, lines, progress = _attempt(job, step.fallback, step.label, runner)
            elevated = True
        problem = None
        if code != 0:
            problem = messages.explain(code, lines, elevated)
        elif step.check:
            problem = step.check(lines)
        if problem is None:
            continue
        job.errors.append("%s %s" % (step.failure, problem) if step.failure else problem)
        # A refused password stops everything; asking again straight away would be rude.
        if step.required or (elevated and code in (126, 127)):
            break
    job.fraction = None
    job.state = "failed" if job.errors else "done"


def _attempt(job, argv, label, runner):
    progress = messages.Progress(label)
    lines = collections.deque(maxlen=400)
    job.status = label
    job.fraction = None
    job.log.append("$ " + " ".join(argv))

    def on_line(line):
        lines.append(line)
        job.log.append(line)
        progress.feed(line)
        job.status = progress.status
        job.fraction = progress.fraction

    code = runner(argv, on_line)
    return code, list(lines), progress


class JobQueue:
    """on_start(job) and on_finish(job) are called on the worker thread."""

    def __init__(self, on_start=None, on_finish=None, runner=run_command):
        self._on_start = on_start
        self._on_finish = on_finish
        self._runner = runner
        self._pending = collections.deque()
        self._current = None
        self._lock = threading.Condition()
        self._thread = None

    def submit(self, job):
        """False if the same change is already running or waiting."""
        with self._lock:
            if self._find(job.key):
                return False
            self._pending.append(job)
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, daemon=True)
                self._thread.start()
            self._lock.notify()
        return True

    def cancel(self, key):
        """Drop a change that has not started. A running one cannot be stopped."""
        with self._lock:
            for job in self._pending:
                if job.key == key:
                    self._pending.remove(job)
                    job.state = "cancelled"
                    return True
        return False

    def _find(self, key):
        jobs = ([self._current] if self._current else []) + list(self._pending)
        return next((job for job in jobs if job.key == key), None)

    def find(self, key):
        with self._lock:
            return self._find(key)

    @property
    def current(self):
        return self._current

    @property
    def waiting(self):
        with self._lock:
            return len(self._pending)

    @property
    def busy(self):
        with self._lock:
            return self._current is not None or bool(self._pending)

    def _work(self):
        while True:
            with self._lock:
                while not self._pending:
                    self._lock.wait()
                job = self._pending.popleft()
                self._current = job
                job.state = "running"
            if self._on_start:
                self._on_start(job)
            try:
                execute(job, self._runner)
            except Exception as error:  # keep the queue alive whatever happens
                job.errors.append("HeapOS Store hit a problem: %s" % error)
                job.state = "failed"
            with self._lock:
                self._current = None
            if self._on_finish:
                self._on_finish(job)
