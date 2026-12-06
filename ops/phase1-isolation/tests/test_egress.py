"""Offline tests of policy rendering. No socket, VM, subprocess or firewall mutation."""

import json
from pathlib import Path
import runpy
import unittest


GUEST = Path(__file__).resolve().parents[1] / "guest"
render = runpy.run_path(str(GUEST / "render-egress.py"))["render"]
DUMMY = json.loads((GUEST / "egress-dummy.example.json").read_text(encoding="utf-8"))


class RenderTests(unittest.TestCase):
    def test_dummy_is_scoped_to_lab_ipv4_and_proxy_uid(self):
        files = render(DUMMY)
        self.assertIn("dstdomain -n allowed.ans.test", files["squid.conf"])
        self.assertIn("http_access deny all", files["squid.conf"])
        self.assertIn("meta skuid 200 ip daddr { 198.18.0.10 } tcp dport 443 accept", files["ans-phase1.nft"])
        self.assertIn("meta skuid 1001 ip daddr 127.0.0.1 tcp dport 3128 accept", files["ans-phase1.nft"])
        self.assertEqual(3, files["ans-phase1.nft"].count("policy drop;"))
        self.assertNotIn("flush ruleset", files["ans-phase1.nft"])

    def test_rejects_scope_expansion_and_config_injection(self):
        for changes in (
            {"runner_uid": 0}, {"proxy_uid": 1001}, {"interface": 'eth0" accept'}, {"interface": "lo"},
            {"resolver": "8.8.8.8"}, {"dummy_tls_addresses": ["8.8.8.8"]},
            {"domains": [".ans.test"]}, {"domains": ["*.ans.test"]},
            {"domains": ["allowed.ans.test\nhttp_access allow all"]}, {"domains": ["allowed.example.org"]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                render(DUMMY | changes)

    def test_service_candidate_requires_explicit_non_dummy_data(self):
        candidate = DUMMY | {"mode": "service-candidate", "resolver": "192.0.2.53",
                             "domains": ["login.example.org"], "dummy_tls_addresses": [],
                             "additional_denied_ipv4": ["192.168.0.0/16"]}
        with self.assertRaises(ValueError):
            render(DUMMY | {"mode": "service-candidate"})
        rendered = render(candidate)
        self.assertIn("192.168.0.0/16", rendered["ans-phase1.nft"])
        self.assertIn("ip daddr != {", rendered["ans-phase1.nft"])
        self.assertIn("tls_tunnel tls_port approved_domain", rendered["squid.conf"])
