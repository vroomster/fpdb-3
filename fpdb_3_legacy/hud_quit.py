"""How fpdb asks its HUD process to quit: a word on the HUD's standard input."""

from __future__ import annotations

import os
import select
import stat

#: Written by fpdb to the HUD's standard input to have it close down in order.
QUIT_REQUEST = "quit\n"


def quit_requested(descriptor: int = 0) -> bool:
    """Whether fpdb has asked this HUD to quit, without ever waiting for it.

    Looked at rather than read from a thread: a blocked read on standard input
    can hang the interpreter's exit, and on Windows any child process started
    meanwhile. A HUD started by hand has no pipe there and is never asked.
    """
    try:
        if os.name == "nt":
            import ctypes
            import msvcrt

            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.PeekNamedPipe.argtypes = [ctypes.c_void_p] * 6
            waiting = ctypes.c_ulong(0)
            handle = msvcrt.get_osfhandle(descriptor)
            if not kernel32.PeekNamedPipe(handle, None, None, None, ctypes.byref(waiting), None) or not waiting.value:
                return False
        elif not stat.S_ISFIFO(os.fstat(descriptor).st_mode) or not select.select([descriptor], [], [], 0)[0]:
            return False
        return QUIT_REQUEST.strip().encode() in os.read(descriptor, 1024)
    except OSError:
        return False
