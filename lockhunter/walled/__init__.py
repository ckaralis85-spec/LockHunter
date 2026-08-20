"""The bridge to the sites that will not be scraped.

Some marketplaces cannot be read from a server at all — they need a real
logged-in browser. The Chrome companion extension reads them in the user's own
session and posts what it found back to this bridge, which is a small HTTP
listener on localhost and nothing more.
"""
