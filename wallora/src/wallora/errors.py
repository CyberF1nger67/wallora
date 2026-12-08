"""Error hierarchy.

``WpeError`` is the base of every error the application raises on purpose: a
message for the user, not a bug.  Anything else that reaches a boundary (the
control socket, a background thread, the main loop) is logged with its
traceback, because it is a bug to fix.
"""


class WpeError(RuntimeError):
    pass


class EngineError(WpeError):
    pass
