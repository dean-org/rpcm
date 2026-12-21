from odoo.tests import TransactionCase, tagged

from ..hooks import rpcms_default_pbms_settings

URL, SENDER = "g2p_pbms.staff_portal_api_url", "g2p_pbms.keymanager_sign_application_id"


@tagged("post_install", "-at_install")
class TestPbmsSettings(TransactionCase):
    """PBMS's View screen (Statistics / Beneficiaries) asks PBMS's staff API for
    the list. It needs the API's address and a sender id, both settings that
    nothing filled in, so the screen failed once a list existed."""

    def setUp(self):
        super().setUp()
        self.params = self.env["ir.config_parameter"].sudo()

    def test_both_are_filled_in(self):
        self.params.set_param(URL, False)
        self.params.set_param(SENDER, False)
        rpcms_default_pbms_settings(self.env)
        self.assertEqual(self.params.get_param(URL), "http://refugee-pbms-staff-api:8000")
        self.assertTrue(self.params.get_param(SENDER))

    def test_the_address_can_come_from_the_environment(self):
        self.params.set_param(URL, False)
        rpcms_default_pbms_settings(self.env, environ={"RPCMS_PBMS_STAFF_API_URL": "http://x:1/"})
        self.assertEqual(self.params.get_param(URL), "http://x:1")

    def test_a_value_already_set_is_kept(self):
        self.params.set_param(URL, "http://configured:9000")
        self.params.set_param(SENDER, "theirs")
        rpcms_default_pbms_settings(self.env)
        self.assertEqual(self.params.get_param(URL), "http://configured:9000")
        self.assertEqual(self.params.get_param(SENDER), "theirs")
