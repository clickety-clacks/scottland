#!/usr/bin/env python3
"""A mapped Wayland window with the app-ID and title given on the command line."""
import sys
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, Gtk

app_id, title = sys.argv[1:3]
app = Gtk.Application(application_id=app_id, flags=Gio.ApplicationFlags.NON_UNIQUE)


def activate(application):
    window = Gtk.ApplicationWindow(application=application, title=title)
    window.set_default_size(320, 200)
    window.present()


app.connect('activate', activate)
app.run([sys.argv[0]])
