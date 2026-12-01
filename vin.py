"""VIN decoding via NHTSA's free vPIC API (no key needed).

https://vpic.nhtsa.dot.gov/api/ - DecodeVinValues returns one flat record per VIN.
"""
import json
import urllib.error
import urllib.request

from validation import VIN_RE

_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}?format=json"
_TIMEOUT_SECONDS = 8


class VinLookupError(Exception):
    """Message is safe to show the user. bad_input=True means the VIN itself was invalid."""

    def __init__(self, message, bad_input=False):
        super().__init__(message)
        self.bad_input = bad_input


def _tidy(make):
    # vPIC returns makes in capitals ("HONDA"); keep short ones like BMW / GMC as-is.
    return make.title() if len(make) > 3 else make


def decode_vin(vin):
    """Return {"vin", "make", "model", "model_year"} (values may be None)."""
    vin = (vin or "").strip().upper()
    if not VIN_RE.match(vin):
        raise VinLookupError("VIN must be exactly 17 letters/digits (no I, O, or Q).", bad_input=True)
    request = urllib.request.Request(_URL.format(vin=vin), headers={"User-Agent": "auto-repair-tracker"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            payload = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise VinLookupError("The VIN lookup service isn't reachable right now. Enter the details by hand.") from exc

    results = payload.get("Results") or [{}]
    data = results[0]
    make, model, year = (data.get("Make") or "").strip(), (data.get("Model") or "").strip(), (data.get("ModelYear") or "").strip()
    if not (make or model or year):
        raise VinLookupError("No vehicle found for that VIN. Check it, or enter the details by hand.",
                             bad_input=True)
    return {
        "vin": vin,
        "make": _tidy(make) or None,
        "model": model or None,
        "model_year": int(year) if year.isdigit() else None,
    }
