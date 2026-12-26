"""Record pointer presses and releases delivered to a fullscreen Wayland client."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


def activate(app):
    window = Gtk.ApplicationWindow(application=app, title="Touchpad seat observer")
    click = Gtk.GestureClick()
    click.set_button(0)
    for signal in ("pressed", "released"):
        click.connect(signal, lambda gesture, *args, label=signal:
                      print(label, gesture.get_current_button(), flush=True))
    window.add_controller(click)
    window.fullscreen()
    window.present()


app = Gtk.Application()
app.connect("activate", activate)
app.run([])
