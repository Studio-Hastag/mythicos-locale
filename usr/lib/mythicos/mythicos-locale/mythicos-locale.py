#!/usr/bin/python3
import configparser, grp, os
import apt_pkg
from gi.repository import GLib
GLib.set_prgname("org.mythicos.locale")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("AccountsService", "1.0")
from gi.repository import Adw, AccountsService, Gio, GLib, Gtk

import common
from common import _
from privileged import apt_run, change_locale
from userenv import UserEnv

REGION_KEYS = ("LC_NUMERIC", "LC_MONETARY", "LC_PAPER", "LC_IDENTIFICATION",
               "LC_NAME", "LC_ADDRESS", "LC_TELEPHONE", "LC_MEASUREMENT")

def locale_path():
    return "/etc/locale.conf" if os.path.exists("/etc/locale.conf") else "/etc/default/locale"

def system_vars():
    try:
        with open(locale_path(), encoding="utf-8") as f:
            return {k.strip(): v.strip().strip("\"'") for k, sep, v in (l.partition("=") for l in f) if sep}
    except FileNotFoundError:
        return {}

class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=_("Language Settings"),
                         default_width=640, default_height=620)
        self.dmrc_path = os.path.join(GLib.get_home_dir(), ".dmrc")
        self.dmrc = configparser.ConfigParser(interpolation=None)
        self.dmrc.optionxform = str
        self.dmrc.read(self.dmrc_path)
        lang = self.dmrc.get("Desktop", "Language", fallback=os.environ.get("LANG", "en_US.UTF-8"))
        lang = common.normalize(lang)
        self.env = UserEnv(lang, common.normalize(os.environ.get("LC_NUMERIC", lang)),
                           common.normalize(os.environ.get("LC_TIME", lang)))
        self.read_pam()
        self.user = AccountsService.UserManager.get_default().get_user(GLib.get_user_name())
        names = set()
        for gid in set(os.getgroups()) | {os.getgid()}:
            try:
                names.add(grp.getgrgid(gid).gr_name)
            except KeyError:
                pass
        self.admin = bool(names & {"adm", "sudo", "wheel", "root"})

        self.nav = Adw.NavigationView()
        self.set_content(self.nav)
        self.build_main()
        self.build_languages()
        self.refresh()

    def read_pam(self):
        try:
            with open(self.env.pam_environment_path, encoding="utf-8") as f:
                for line in f:
                    key, _sep, value = line.strip().partition("=")
                    value = common.normalize(value.strip("\"'"))
                    if key == "LC_NUMERIC":
                        self.env.current_region = value
                    elif key == "LC_TIME":
                        self.env.current_time = value
        except FileNotFoundError:
            pass

    def page(self, title, content, button=None):
        bar = Adw.HeaderBar()
        if button:
            bar.pack_end(button)
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(bar)
        return Adw.NavigationPage(title=title, child=view)

    def build_main(self):
        content = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        content.add(group)
        self.combos = []
        for attr, title, subtitle in (
                ("current_language", _("Language"), _("Language, interface...")),
                ("current_region", _("Region"), _("Numbers, currency, addresses, measurement...")),
                ("current_time", _("Time format"), _("Date and time..."))):
            row = Adw.ComboRow(title=title, subtitle=subtitle, enable_search=True)
            row.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
            handler = row.connect("notify::selected", self.on_selected, attr)
            group.add(row)
            self.combos.append((row, attr, handler))

        if self.admin:
            system = Adw.PreferencesGroup()
            content.add(system)
            self.system_row = Adw.ActionRow(title=_("System locale"))
            self.apply_button = Gtk.Button(label=_("Apply System-Wide"), valign=Gtk.Align.CENTER)
            self.apply_button.connect("clicked", self.apply_system)
            self.system_row.add_suffix(self.apply_button)
            system.add(self.system_row)
            manage = Adw.ActionRow(title=_("Install / Remove Languages..."), activatable=True)
            manage.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            manage.connect("activated", lambda r: self.nav.push(self.languages_page))
            system.add(manage)
        self.nav.add(self.page(_("Language Settings"), content))

    def build_languages(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.progress = Gtk.ProgressBar(visible=False)
        box.append(self.progress)
        self.lang_page = Adw.PreferencesPage(vexpand=True)
        self.group = None
        box.append(self.lang_page)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Add a new language"))
        add.connect("clicked", self.show_add)
        self.languages_page = self.page(_("Install / Remove Languages"), box, add)

    def refresh(self):
        self.installed = common.installed()
        labels = [common.label(n) for n in self.installed]
        for row, attr, handler in self.combos:
            row.handler_block(handler)
            row.set_model(Gtk.StringList.new(labels))
            current = getattr(self.env, attr)
            row.set_selected(self.installed.index(current) if current in self.installed
                             else Gtk.INVALID_LIST_POSITION)
            row.handler_unblock(handler)
        if not self.admin:
            return
        self.refresh_system()
        apt_pkg.init()
        cache = apt_pkg.Cache(None)
        if self.group:
            self.lang_page.remove(self.group)
        self.group = Adw.PreferencesGroup()
        self.lang_page.add(self.group)
        used = {getattr(self.env, a) for _r, a, _h in self.combos}
        used.add(common.normalize(system_vars().get("LANG", "")))
        for name in self.installed:
            missing = common.missing_packs(name, cache)
            row = Adw.ActionRow(title=GLib.markup_escape_text(common.label(name)),
                                subtitle=_("Some language packs are missing") if missing else _("Fully installed"))
            image = Gtk.Image.new_from_file(common.flag(name))
            image.set_pixel_size(22)
            row.add_prefix(image)
            if missing:
                b = Gtk.Button(icon_name="folder-download-symbolic", valign=Gtk.Align.CENTER,
                               tooltip_text=_("Install language packs"))
                b.connect("clicked", lambda _b, m=missing: self.install(m))
                row.add_suffix(b)
            r = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                           tooltip_text=_("Remove the selected language"), sensitive=name not in used)
            r.connect("clicked", lambda _b, n=name: self.ask_remove(n))
            row.add_suffix(r)
            self.group.add(row)

    def refresh_system(self):
        v = system_vars()
        lang = v.get("LANG")
        parts = []
        for prefix, key in ((_("Language:"), "LANG"), (_("Region:"), "LC_NUMERIC"), (_("Time format:"), "LC_TIME")):
            value = v.get(key, lang)
            parts.append(f"{prefix} {common.label(value) if value else _('No locale defined')}")
        self.system_row.set_subtitle(GLib.markup_escape_text("\n".join(parts)))

    def on_selected(self, row, _param, attr):
        index = row.get_selected()
        if index >= len(self.installed):
            return
        name = self.installed[index]
        setattr(self.env, attr, name)
        if attr == "current_language":
            if self.user.is_loaded():
                self.user.set_language(name)
            if not self.dmrc.has_section("Desktop"):
                self.dmrc.add_section("Desktop")
            self.dmrc.set("Desktop", "Language", name)
            with open(self.dmrc_path, "w", encoding="utf-8") as f:
                self.dmrc.write(f, space_around_delimiters=False)
        self.env.set_pam_environment()
        self.env.set_xsessionrc()
        self.refresh()

    def apply_system(self, button):
        e = self.env
        values = {"LANG": e.current_language, "LANGUAGE": e.current_language.replace(".UTF-8", ""),
                  "LC_TIME": e.current_time, **dict.fromkeys(REGION_KEYS, e.current_region)}
        button.set_sensitive(False)

        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as error:
                self.error(error.message)
            button.set_sensitive(True)
            self.refresh()

        Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call(
            "org.freedesktop.locale1", "/org/freedesktop/locale1", "org.freedesktop.locale1",
            "SetLocale", GLib.Variant("(asb)", ([f"{k}={v}" for k, v in values.items()], True)),
            None, Gio.DBusCallFlags.NONE, GLib.MAXINT32, None, done)

    def busy(self, state):
        self.languages_page.set_sensitive(not state)
        self.progress.set_visible(state)
        self.progress.set_fraction(0)

    def error(self, message):
        dialog = Adw.AlertDialog(body=message)
        dialog.add_response("close", _("Close"))
        dialog.present(self)

    def confirm(self, heading, body, action, yes, no=None):
        dialog = Adw.AlertDialog(heading=heading, body=body, close_response="cancel")
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("yes", action)
        dialog.set_response_appearance("yes", Adw.ResponseAppearance.DESTRUCTIVE
                                       if action == _("Remove") else Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda d, r: yes() if r == "yes" else no and no())
        dialog.present(self)

    def finish(self, ok, message=""):
        self.busy(False)
        if message:
            self.error(message)
        self.refresh()

    def apt_confirm(self, packages, yes, no):
        self.confirm(_("Install language packs"), "\n".join(packages), _("Install"), yes, no)

    def install(self, packages):
        self.busy(True)

        def updated(ok, message):
            if ok:
                apt_run("install", packages, self.progress.set_fraction, self.apt_confirm, self.finish)
            else:
                self.finish(ok, message)

        apt_run("update", None, self.progress.set_fraction, self.apt_confirm, updated)

    def pulse(self, action, name, done):
        self.busy(True)
        timer = GLib.timeout_add(100, lambda: self.progress.pulse() or True)

        def ended(ok, message):
            GLib.source_remove(timer)
            done(ok, message)

        change_locale(action, name, ended)

    def ask_remove(self, name):
        def removed(ok, message):
            code = common.split(name)[0]
            if ok and not any(common.split(n)[0] == code for n in common.installed()):
                apt_pkg.init()
                packs = common.missing_packs(name, apt_pkg.Cache(None), only_installed=True)
                if packs:
                    apt_run("remove", packs, self.progress.set_fraction,
                            lambda p, yes, no: self.confirm(_("Remove"), "\n".join(p), _("Remove"), yes, no),
                            self.finish)
                    return
            self.finish(ok, message)

        self.confirm(common.label(name), "", _("Remove"), lambda: self.pulse("remove", name, removed))

    def show_add(self, _button):
        dialog = Adw.Dialog(title=_("Add a New Language"), content_width=440, content_height=520)
        search = Gtk.SearchEntry(margin_start=12, margin_end=12, margin_bottom=6)
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START,
                              margin_start=12, margin_end=12, margin_bottom=12)
        listbox.add_css_class("boxed-list")
        for name in sorted(set(common.supported()) - set(self.installed), key=common.label):
            row = Adw.ActionRow(title=GLib.markup_escape_text(common.label(name)), activatable=True)

            def chosen(_row, n=name):
                dialog.close()
                self.pulse("add", n, self.finish)

            row.connect("activated", chosen)
            listbox.append(row)
        listbox.set_filter_func(lambda r: search.get_text().lower() in r.get_title().lower())
        search.connect("search-changed", lambda s: listbox.invalidate_filter())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(search)
        box.append(Gtk.ScrolledWindow(child=listbox, vexpand=True))
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        dialog.present(self)

app = Adw.Application(application_id="org.mythicos.locale")
app.connect("activate", lambda a: (a.get_active_window() or Window(a)).present())
app.run()
