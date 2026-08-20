"""Runtime preferences the service layer reads and the GUI sets.

_SHIPTO is the country the user said they can receive from. It is set once
from config when the app starts (and again when the setting changes) and read
by the eBay Browse API call, the ship-to display filter and the results strip.

It is MUTATED IN PLACE, never rebound - every writer calls .update() - which
is what lets one dict be shared by the GUI and the marketplace adapters
without either importing the other. Do not replace it with a new dict.
"""


_SHIPTO = {"name": "", "iso2": "", "aliases": ()}
