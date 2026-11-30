"""Check the documented Squad interfaces against the Decision 17 contract."""

from pathlib import Path
import re
import unittest


DOC = Path(__file__).resolve().parents[1] / "docs" / "s3rch-interfaces.md"


class SquadInterfaceDocsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = DOC.read_text(encoding="utf-8")
        parts = re.split(r"^## (.+)\n", doc, flags=re.MULTILINE)
        cls.sections = dict(zip(parts[1::2], parts[2::2]))

    def test_required_service_routes_are_documented(self):
        routes = {
            "ACL signed graph sources (Squad)": (
                "POST /api/v1/acl/sociacl/statements/{scope}/snapshot",
                "POST /api/v1/acl/sociacl/statements/{scope}/append",
                "POST /api/v1/acl/sociacl/statements/{scope}/forum-update",
                "POST /api/v1/acl/sociacl/delegations/{scope}/snapshot",
                "POST /api/v1/acl/sociacl/delegations/{scope}/append",
                "POST /api/v1/acl/sociacl/credential-source/read",
            ),
            "Spanopticon tenant storage (Squad)": (
                "GET|PUT|DELETE /api/v1/storage/records/{namespace}/{name}",
                "POST /api/v1/storage/replays/{namespace}/{nonce}",
            ),
            "Plane forum bot routes (Squad)": (
                "POST /api/v1/hypermesh/bots/{botId}/forum/tasks",
                "POST /api/v1/hypermesh/bots/{botId}/forum/control",
                "POST /api/v1/hypermesh/bots/{botId}/forum/control-current",
            ),
        }
        for section, paths in routes.items():
            for path in paths:
                with self.subTest(section=section, route=path):
                    self.assertIn(f"`{path}`", self.sections[section])

    def test_identity_credentials_and_plane_authority_match_decision_17(self):
        requirements = {
            "Squad identity, sessions and service credentials": (
                "one session manager",
                "an asymmetric key",
                "the SEA public key as the subject",
                "`purpose` claim",
                "`user` or `agent`",
                "one service credential for ACL and storage",
                "no per-forum or per-squad credentials",
            ),
            "Spanopticon tenant storage (Squad)": ("PostgreSQL-backed",),
            "Plane forum bot routes (Squad)": (
                "SEA-signed delegation",
                "signed bot binding through ACL",
                "bot, lease, tenant and payer",
                "linked Hypermesh account",
                "no Plane roster",
                "ACL commits only with a confirmed Plane decision",
            ),
        }
        for section, phrases in requirements.items():
            prose = " ".join(self.sections[section].split())
            for phrase in phrases:
                with self.subTest(section=section, requirement=phrase):
                    self.assertIn(phrase, prose)

    def test_squad_contract_excludes_retired_pilot_configuration(self):
        for section, content in self.sections.items():
            if "Squad" in section:
                with self.subTest(section=section):
                    self.assertNotRegex(
                        " ".join(content.lower().split()),
                        r"\bpilot\b|hm_fop_|hm_fcm_|forumcommit|controlcredential|"
                        r"identity_session_secret|hs256|separate (?:read|write|keys)|shared tenant uuid",
                    )
