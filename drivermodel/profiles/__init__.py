"""Registry of calibrated profiles. An entity gets a fair value only when it has a profile here.

'calibrated' = constants and paths are sourced and the engine has been validated for that structure.
"""
from .abuk import PROFILE as _ABUK

PROFILES = {"ABUK.CA": _ABUK}
