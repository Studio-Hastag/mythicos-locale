#!/usr/bin/python3
import threading
import apt_pkg
from gi.repository import GLib
GLib.set_prgname("org.mythicos.locale.im")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from common import SHARE, _
from privileged import apt_run
from ImConfig.ImConfig import ImConfig

N_ = str

LANGS = (("zh-hans", N_("Simplified Chinese")), ("zh-hant", N_("Traditional Chinese")), ("ja", N_("Japanese")),
         ("th", N_("Thai")), ("vi", N_("Vietnamese")), ("ko", N_("Korean")), ("te", N_("Telugu")))

def packages(code):
    methods = ("ibus",) if code == "te" else ("fcitx", "ibus")
    found = []
    for path in [f"locale/{code}"] + list(methods):
        with open(f"{SHARE}/iminfo/{path}.info", encoding="utf-8") as f:
            for line in map(str.strip, f):
                if line and not line.startswith("#") and line not in found:
                    found.append(line)
    return found

class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=_("Input Method"), default_width=520, default_height=600)
        self.config = ImConfig()
        self.choices = ["none"]
        self.progress = Gtk.ProgressBar(visible=False)
        self.page = Adw.PreferencesPage(vexpand=True)
        top = Adw.PreferencesGroup()
        self.combo = Adw.ComboRow(title=_("Input method framework:").rstrip(" :："), sensitive=False)
        self.handler = self.combo.connect("notify::selected", self.on_changed)
        top.add(self.combo)
        self.page.add(top)
        group = Adw.PreferencesGroup()
        self.page.add(group)
        self.buttons = []
        for code, name in LANGS:
            row = Adw.ActionRow(title=_(name))
            button = Gtk.Button(valign=Gtk.Align.CENTER)
            button.connect("clicked", self.install, code)
            row.add_suffix(button)
            group.add(row)
            self.buttons.append((button, code))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.progress)
        box.append(self.page)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_content(view)
        self.refresh()

    def refresh(self):
        apt_pkg.init()
        cache = apt_pkg.Cache(None)
        for button, code in self.buttons:
            missing = [p for p in packages(code)
                       if p in cache and cache[p].current_state != apt_pkg.CURSTATE_INSTALLED]
            button.set_label(_("Install") if missing else _("Already installed"))
            button.set_sensitive(bool(missing))
            button.set_tooltip_text("\n".join(missing))
            button.missing = missing
        if self.config.available():
            threading.Thread(target=self.load, daemon=True).start()

    def load(self):
        self.config.init()
        GLib.idle_add(self.show_methods, self.config.getCurrentInputMethod(),
                      self.config.getAvailableInputMethods())

    def show_methods(self, current, available):
        names = {"ibus": "IBus", "fcitx": "Fcitx", "fcitx5": "Fcitx 5", "scim": "SCIM",
                 "uim": "UIM", "xim": _("XIM")}
        self.choices = ["none"] + available
        self.combo.handler_block(self.handler)
        self.combo.set_model(Gtk.StringList.new([_("None")] + [names.get(i, i) for i in available]))
        self.combo.set_selected(self.choices.index(current) if current in self.choices else 0)
        self.combo.handler_unblock(self.handler)
        self.combo.set_sensitive(True)

    def on_changed(self, combo, _param):
        self.config.setInputMethod(self.choices[combo.get_selected()])

    def confirm(self, extra, yes, no):
        dialog = Adw.AlertDialog(heading=_("Install language packs"), body="\n".join(extra), close_response="no")
        dialog.add_response("no", _("Cancel"))
        dialog.add_response("yes", _("Install"))
        dialog.connect("response", lambda d, r: yes() if r == "yes" else no())
        dialog.present(self)

    def finish(self, ok, message=""):
        self.page.set_sensitive(True)
        self.progress.set_visible(False)
        if message:
            dialog = Adw.AlertDialog(body=message)
            dialog.add_response("close", _("Close"))
            dialog.present(self)
        self.refresh()

    def install(self, button, code):
        missing = button.missing
        self.page.set_sensitive(False)
        self.progress.set_visible(True)

        def updated(ok, message):
            if ok:
                apt_run("install", missing, self.progress.set_fraction, self.confirm, self.finish)
            else:
                self.finish(ok, message)

        apt_run("update", None, self.progress.set_fraction, self.confirm, updated)

app = Adw.Application(application_id="org.mythicos.locale.im")
app.connect("activate", lambda a: (a.get_active_window() or Window(a)).present())
app.run()
