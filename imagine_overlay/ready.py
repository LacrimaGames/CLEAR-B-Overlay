"""Why an action can't be used yet: its button is greyed out, and hovering over it says what to do
(theme.guard in the app, the overlays' headers over the game). Reasons are short sentences
without a full stop; None means ready.

Only one of the app's runs at a time (each clicks in the game): Repair All or the repair kits,
Auto Mixing, a warp, a gear swap, Store in Tank, the UI Fixer.
"""


def busy(app, me=None):
    """Why another of the app's runs stops one of kind `me` ("repair", "mixing", "teleport",
    "gear", "store", "fixer") now, or None."""
    from . import safety
    if safety.items_at_risk():
        return safety.LOSS_STOPPED
    if me != "repair" and getattr(app, "busy", None) is not None:
        return f"Wait for the repair on {app.busy.label()} to finish"
    mixer = getattr(app, "mixer", None)
    if me != "mixing" and mixer is not None and mixer.busy():
        return "Wait for Auto Mixing to finish"
    teleports = getattr(app, "teleports", None)
    if me != "teleport" and teleports is not None and teleports.busy():
        return "Wait for the warp to finish"
    gear = getattr(app, "gear", None)
    if me != "gear" and gear is not None and getattr(gear, "running", None) is not None:
        return "Wait for the gear swap to finish"
    if me != "store" and getattr(app, "storing", None) is not None:
        return "Wait for Store in Tank to finish"
    fixer = getattr(app, "ui_fixer", None)
    if me != "fixer" and fixer is not None and getattr(fixer, "running", None) is not None:
        return "Wait for the UI Fixer to finish"
    return None


def logged_in(client):
    """Why `client` can't act: not logged in. None when it can."""
    if client is None or not getattr(client, "name", None):
        return "Log in with this character first"
    return None


def kits(app, client, settings, durability_items):
    """Why Restore durability with Repair kits can't run for `client` now, or None."""
    from .repair import kits as KITS
    why = logged_in(client) or busy(app)
    if why:
        return why
    if durability_items is not None and all(g.shown >= g.most for g in durability_items):
        return "Nothing has lost durability"
    try:
        counts = {}
        for item, n in (client.reads.inventory() or {}).values():
            counts[item] = counts.get(item, 0) + n
    except Exception:
        return None                  # (can't tell: the run itself says)
    if not any(counts.get(i, 0) for i in KITS.kit_order(settings.get("kits_use_hyper", False))):
        hyper = any(counts.get(i, 0) for i in KITS.HYPER_KITS)
        return ("You only have Hyper Repair Tools. Enable “Use Hyper Repair Tools when all other kits have run "
                "out” under Tools → Repair."
                if hyper else "No Repair Kits in your inventory")
    return None
