"""A background run (runjob) sets `hook`; the model call and the sprint loop call `touch` so the watcher can tell a slow step from a stuck one."""

hook = None


def touch() -> None:
    if hook:
        hook()
