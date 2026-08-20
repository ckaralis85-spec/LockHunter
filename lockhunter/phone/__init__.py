"""The phone companion: the LAN server the desktop runs, and its discovery.

Nothing here draws anything. The desktop hands the server a set of callbacks —
read the collection, run a search, hide a URL — and the phone page talks to it
over HTTP on the local network. That injection is what lets the whole thing be
tested headlessly against stubs.
"""
