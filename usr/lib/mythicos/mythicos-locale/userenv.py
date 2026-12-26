import os
from gi.repository import GLib

DROPPED_VARIABLES = ('PAPERSIZE',)
XSESSIONRC_SOURCED = os.path.exists("/etc/X11/Xsession.d/40x11-common_xsessionrc")
XPROFILE_BLOCK_START = "# Locale settings written by mintlocale"
XPROFILE_BLOCK_END = "# End of the locale settings written by mintlocale"

class UserEnv:
    def __init__(self, language, region, time):
        self.current_language, self.current_region, self.current_time = language, region, time
        home = GLib.get_home_dir()
        self.pam_environment_path = os.path.join(home, ".pam_environment")
        self.xsessionrc_path = os.path.join(home, ".xsessionrc")
        self.xprofile_path = os.path.join(home, ".xprofile")

    def get_locale_variables(self):
        shortlocale = self.current_language
        if "." in self.current_language:
            shortlocale = self.current_language.split(".")[0]

        variables = {}
        for lc_variable in ['LC_NUMERIC', 'LC_MONETARY', 'LC_PAPER', 'LC_NAME', 'LC_ADDRESS', 'LC_TELEPHONE', 'LC_MEASUREMENT', 'LC_IDENTIFICATION']:
            variables[lc_variable] = self.current_region
        variables['LC_TIME'] = self.current_time
        variables['LANGUAGE'] = shortlocale
        variables['LANG'] = self.current_language
        return variables

    def write_env_file(self, path, variables, prefix="", dropped=()):
        lines = []
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as env_file:
                lines = env_file.read().splitlines()

        content = []
        present = []
        for line in lines:
            name = line.split("=")[0].strip()
            if name.startswith("export "):
                name = name[len("export "):].strip()
            if name in dropped:
                continue
            if name in variables:
                content.append("%s%s=%s" % (prefix, name, variables[name]))
            else:
                content.append(line)
            present.append(name)

        for name, value in variables.items():
            if name not in present:
                content.append("%s%s=%s" % (prefix, name, value))

        with open(path, 'w', encoding='utf-8') as env_file:
            env_file.write("\n".join(content) + "\n")

    def set_pam_environment(self):
        variables = self.get_locale_variables()
        dropped = DROPPED_VARIABLES
        if "XDG_SEAT_PATH" not in os.environ:
            # MDM takes the language from .dmrc, having it here as well confuses it
            for lc_variable in ('LANGUAGE', 'LANG'):
                del variables[lc_variable]
            dropped += ('LANGUAGE', 'LANG')

        self.write_env_file(self.pam_environment_path, variables, dropped=dropped)

    def set_xsessionrc(self):
        # Xsession sources this file without "set -a", so plain assignments would
        # stay shell local and never reach the session
        self.write_env_file(self.xsessionrc_path, self.get_locale_variables(), prefix="export ", dropped=DROPPED_VARIABLES)
        if not XSESSIONRC_SOURCED:
            self.set_xprofile()

    def set_xprofile(self):
        # ~/.xprofile is a script of the user's own, so keep our variables in a
        # block of their own and leave every other line alone
        lines = []
        if os.path.exists(self.xprofile_path):
            with open(self.xprofile_path, 'r', encoding='utf-8') as xprofile:
                lines = xprofile.read().splitlines()

        content = []
        block = None
        for line in lines:
            if block is None and line == XPROFILE_BLOCK_START:
                block = [line]
            elif block is not None and line == XPROFILE_BLOCK_END:
                block = None
            elif block is not None:
                block.append(line)
            else:
                content.append(line)
        if block is not None:
            # No end marker, the lines after the start one may not be ours
            content += block[1:]

        content.append(XPROFILE_BLOCK_START)
        for name, value in self.get_locale_variables().items():
            content.append("export %s=%s" % (name, value))
        content.append(XPROFILE_BLOCK_END)

        with open(self.xprofile_path, 'w', encoding='utf-8') as xprofile:
            xprofile.write("\n".join(content) + "\n")
