"""The marketplace probe layer.

Import from `lockhunter.marketplaces.probes`, not from this package. A
`from ... import *` here would give this module its own bindings of all 178
names, and lock_hunter.py's façade — which keeps a patched name in step
across every module holding it — could not see them. A test that faked the
network would then be silently bypassed by anything importing the short way.
"""
