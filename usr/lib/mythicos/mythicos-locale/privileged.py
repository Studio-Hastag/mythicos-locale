"""Appels privilégiés depuis l'interface (qui tourne en utilisateur normal)."""
from gi.repository import Gio, GLib
from aptkit import client, enums   # pas simpleclient : il impose GTK 3

HELPER = "/usr/lib/mythicos/mythicos-locale/helper"

def change_locale(action, name, done):
    """done(ok, message) est appelé à la fin, sans figer la fenêtre."""
    proc = Gio.Subprocess.new(["pkexec", HELPER, action, name],
                              Gio.SubprocessFlags.STDERR_PIPE)

    def finished(p, result):
        try:
            _, _, err = p.communicate_utf8_finish(result)
        except GLib.Error as e:
            done(False, e.message)
            return
        done(p.get_successful(), err.strip())

    proc.communicate_utf8_async(None, None, finished)


def apt_run(action, packages, progress, confirm, done):
    """action : update, install ou remove. done(ok, message) n'est appelé qu'une fois."""
    ended = []

    def end(ok, message=""):
        if not ended:
            ended.append(True)
            done(ok, message)

    def fail(error):
        end(False, str(error))

    try:
        apt = client.AptClient()
        if action == "update":
            trans = apt.update_cache()
        elif action == "install":
            trans = apt.install_packages(packages)
        else:
            trans = apt.remove_packages(packages)
        trans.set_debconf_frontend("gnome")
        trans.connect("progress-changed", lambda t, p: progress(p / 100))
        trans.connect("finished", lambda t, state: end(state == enums.EXIT_SUCCESS))

        def run():
            trans.run(reply_handler=lambda: None, error_handler=fail)

        def simulated():
            extra = sorted({str(p) for group in trans.dependencies for p in group})
            if extra:
                confirm(extra, run, lambda: end(False))
            else:
                run()

        if action == "update":
            run()
        else:
            trans.simulate(reply_handler=simulated, error_handler=fail)
    except Exception as e:
        fail(e)
