"""PBMS looks like OpenG2P's play PBMS (18 Dec 2026).

Play runs the MuK theme that ships with PBMS: the apps bar on the left and its
colours. Our copy of the OpenG2P theme painted the bar black and drew a logo
over the menus, which is what made our PBMS look unlike play.
"""

from pathlib import Path

from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPlayLook(TransactionCase):
    def test_the_muk_theme_is_installed(self):
        for name in ("muk_web_theme", "muk_web_appsbar", "muk_web_colors"):
            mod = self.env["ir.module.module"].search([("name", "=", name)])
            self.assertEqual(mod.state, "installed", name)

    def test_our_theme_no_longer_paints_over_it(self):
        css = Path(get_module_path("pbms_theme_extension"), "static/src/css/style.css").read_text()
        self.assertNotIn("#121111", css, "black menu bar")
        self.assertNotIn("openg2p-white.png", css, "logo drawn over the menus")
