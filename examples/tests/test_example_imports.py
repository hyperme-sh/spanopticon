"""The sample services use PostgreSQL and asymmetric signing."""
import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class ExampleImportTests(unittest.TestCase):
    def test_examples_avoid_sqlite_and_shared_key_signing(self):
        for directory in ("examples/settlement", "examples/operator", "profiles/minimum"):
            for path in (ROOT / directory).rglob("*.py"):
                with self.subTest(source=path.relative_to(ROOT)):
                    tree = ast.parse(path.read_text(), filename=str(path))
                    nodes = list(ast.walk(tree))
                    imports = {item.name.split(".")[0] for node in nodes if isinstance(node, ast.Import)
                               for item in node.names}
                    imports.update(node.module.split(".")[0] for node in nodes
                                   if isinstance(node, ast.ImportFrom) and node.module and not node.level)
                    self.assertNotIn("sqlite3", imports)
                    if path != ROOT / "examples/operator/passwords.py":
                        self.assertNotIn("hmac", imports)
                        continue
                    attributes = {node.attr for node in nodes if isinstance(node, ast.Attribute)
                                  and isinstance(node.value, ast.Name) and node.value.id == "hmac"}
                    self.assertEqual(attributes, {"compare_digest"})

    def test_selective_issuer_images_copy_the_verifier_module(self):
        for filename in ("profiles/minimum/Dockerfile", "verification/Dockerfile"):
            with self.subTest(dockerfile=filename):
                copy = next(line for line in (ROOT / filename).read_text().splitlines()
                            if line.startswith("COPY ") and "examples/operator/identity.py" in line)
                self.assertIn("examples/operator/passwords.py", copy.split())
