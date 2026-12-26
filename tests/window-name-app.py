#!/usr/bin/env python3
"""A mapped Wayland window with the app-ID and title given on the command line.

usage: window-name-app.py APP_ID TITLE [TITLE_FILE]
With TITLE_FILE, the window takes that file's first line as its title whenever it changes.
"""
from pathlib import Path
import sys
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, Gtk

app_id, title = sys.argv[1:3]
title_file = Path(sys.argv[3]) if len(sys.argv) > 3 else None
app = Gtk.Application(application_id=app_id, flags=Gio.ApplicationFlags.NON_UNIQUE)


def activate(application):
    window = Gtk.ApplicationWindow(application=application, title=title)
    window.set_default_size(480, 320)
    window.present()

    def follow():
        try:
            wanted = title_file.read_text().splitlines()[0]
        except (OSError, IndexError):
            return True
        if wanted and wanted != window.get_title():
            window.set_title(wanted)
        return True
    if title_file:
        GLib.timeout_add(100, follow)


app.connect('activate', activate)
app.run([sys.argv[0]])
