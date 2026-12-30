"""Check the documented Squad interfaces against the static-client contract."""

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
        cls.full_doc = " ".join(doc.split())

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

    def test_static_client_identity_and_tenant_overlay(self):
        requirements = {
            "Tenant overlay and deployment catalog": (
                "deploy/spanopticon/overlay.json",
                "plane_overlay: \"s3rch\"",
                "shared-issuer",
                "deployment/product_overlay.py",
                "deployment/tenants.py",
                "product_oidc",
                "publicClient: true",
                'pkce.code.challenge.method: "S256"',
                "/api/identity/oauth/callback",
            ),
            "Static client identity and browser-direct Spanopticon APIs": (
                "pure static client",
                "zero API routes",
                "PKCE",
                "S256",
                "s3rch-web",
                "Authorization: Bearer",
                "CPEDGE_CORS_ORIGINS",
                "no per-forum or per-squad",
                "tenant API key",
            ),
            "Public-feed CORS and SSRF boundaries": (
                "/api/ingest",
                "/api/feed/media",
                "/api/feed/conversation",
                "/api/live",
                "Spanopticon's public gateway",
                "NEXT_PUBLIC_INGEST_URL",
                "NEXT_PUBLIC_FEED_MEDIA_URL",
                "NEXT_PUBLIC_CONVERSATION_URL",
                "NEXT_PUBLIC_LIVE_URL",
                "public_lookups",
            ),
            "Wallet-to-OAuth linking": (
                "auth-service",
                "credential-source/read",
                "pairing direct between devices",
            ),
            "GunDB bootstrap peer (network placement)": (
                "/gun",
                "/feed-cache/snapshot.json",
            ),
        }
        for section, phrases in requirements.items():
            prose = " ".join(self.sections[section].split())
            for phrase in phrases:
                with self.subTest(section=section, requirement=phrase):
                    self.assertIn(phrase, prose)

    def test_browser_collections_separate_authority_and_storage(self):
        section = self.sections["Static browser collections"]
        mandatory = {
            "Squad forum composition": ("acl:statements:write", "acl:delegations:read", "visor-roster"),
            "Media objects": ("/api/v1/acl/sociacl/media", "NEXT_PUBLIC_MEDIA_URL", "storage:media:payload:read"),
            "Signed vault": ("POST /api/v1/acl/sociacl/vault", "acl:vault:write", "acl-service/issues/337"),
            "Grant-key reads": ("acl:statements:read", "issuedAt", "denied", "unavailable"),
            "TURN allocation": ("turn:allocate", "/api/v1/turn/allocate"),
        }
        for title, phrases in mandatory.items():
            contract = section.split("### " + title + "\n")[1].split("\n### ")[0]
            for phrase in phrases:
                with self.subTest(surface=title, phrase=phrase):
                    self.assertIn(phrase, contract)
        for phrase in ("S3RCH_SPANOPTICON_TENANT_ID", "OPTIONS", "Authorization: Bearer"):
            self.assertIn(phrase, section)

    def test_squad_authority_and_plane_contract(self):
        requirements = {
            "Static client identity and browser-direct Spanopticon APIs": (
                "SEA public key",
                "ACL credential source",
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

    def test_static_client_contract_excludes_retired_server_session_manager(self):
        identity = " ".join(self.sections["Static client identity and browser-direct Spanopticon APIs"].split())
        for phrase in (
            "one session manager",
            "an asymmetric key",
            "the SEA public key as the subject",
            "one service credential for ACL and storage",
        ):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, identity)

    def test_squad_contract_excludes_retired_pilot_configuration(self):
        for section, content in self.sections.items():
            if "Squad" in section:
                with self.subTest(section=section):
                    self.assertNotRegex(
                        " ".join(content.lower().split()),
                        r"\bpilot\b|hm_fop_|hm_fcm_|forumcommit|controlcredential|"
                        r"identity_session_secret|hs256|separate (?:read|write|keys)|shared tenant uuid",
                    )