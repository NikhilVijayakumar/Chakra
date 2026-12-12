"""Is the internet reachable? The bot checks once a round. While it is down nothing is sent (a failed send would use up a message's tries) and
nothing is polled; the messages wait in the outbox. When it comes back one message says how long it was down."""
from __future__ import annotations

import socket
import time

from . import dhi

HOSTS = (("1.1.1.1", 443), ("8.8.8.8", 53))  # two unrelated networks: one being down is not "the internet is down"


def online(timeout: float = 3) -> bool:
    for host in HOSTS:
        try:
            socket.create_connection(host, timeout).close()
            return True
        except OSError:
            continue
    return False


def track(ctx) -> bool:
    """Check now, remember when the state changed, and say so once when the internet returns."""
    up, c = online(), dhi.db(ctx)
    was = c.execute("SELECT v FROM kv WHERE k='net:down_since'").fetchone()
    if not up and not was:
        c.execute("INSERT OR REPLACE INTO kv VALUES ('net:down_since', ?)", (str(ctx.now()),))
    elif up and was:
        c.execute("DELETE FROM kv WHERE k='net:down_since'")
        minutes = max(1, round((ctx.now() - float(was["v"])) / 60))
        dhi.notify_all(ctx, f"net:back:{was['v']}", f"The internet is back. It was down for about {minutes} minute(s); work that was paused is retried.")
    c.commit()
    return up
