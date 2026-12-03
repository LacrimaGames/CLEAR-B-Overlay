"""HTTPS for the app's own downloads from new-moon-bazaars.link (the prices, the tarot and soul
stone names): checked against Windows' own certificate authorities and also against certifi's
list, shipped with the app. Reported: "certificate has expired" on a PC whose Windows list was
outdated (Windows Update off), while the site's certificate was fine.
"""
import logging
import ssl
import threading

log = logging.getLogger("tls")
_lock = threading.Lock()
_context = []

# What a failed certificate check says to the player (it isn't the app's or the site's doing)
CHECK_FAILED = ("the site's certificate couldn't be checked on this PC: make sure your PC's date and time "
                "are right (Windows Settings, Time & Language, Set time automatically)")


def context():
    """The SSL context for the app's downloads (made once)."""
    with _lock:
        if not _context:
            ctx = ssl.create_default_context()           # (Windows' own authorities)
            try:
                import certifi
                ctx.load_verify_locations(cafile=certifi.where())
            except Exception as e:                        # (running from source without it)
                log.info("certifi's certificate list isn't there: Windows' own only (%s)", e)
            _context.append(ctx)
        return _context[0]


def explained(error):
    """`error`'s text, with what to do when it is a failed certificate check."""
    text = str(error)
    return CHECK_FAILED if "CERTIFICATE_VERIFY_FAILED" in text else text
