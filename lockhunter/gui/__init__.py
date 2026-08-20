"""The only part of the app allowed to import tkinter.

tests/test_layering.py enforces that in both directions. Anything in here that
runs before the window exists must import tkinter INSIDE the function, because
the two build helpers run on machines with no Tk.
"""
