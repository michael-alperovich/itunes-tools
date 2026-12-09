"""iLibrarian: shows, verifies and (later) edits the metadata of one song at a time (ADR 001).

The modules of this package hold Qt-free processes over the shared clients, so every action of the window
can run without a UI (D18). ``ui/`` holds the window and is the only part that imports Qt.
"""
