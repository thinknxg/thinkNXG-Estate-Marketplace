"""Fast tests that need no site or database.

    cd apps/thinknxg_estate_marketplace && ../../env/bin/python -m unittest discover -s thinknxg_estate_marketplace/tests/unit -t .
"""

import filecmp
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def load(path, name):
	spec = importlib.util.spec_from_file_location(name, path)
	mod = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(mod)
	return mod


class TestSigningParity(unittest.TestCase):
	"""The connector ships its own copy of the signing module; both sides must agree byte for byte."""

	def test_files_identical(self):
		hub = os.path.join(REPO, "thinknxg_estate_marketplace", "utils", "signing.py")
		erp = os.path.join(REPO, "connector", "thinknxg_estate_connector", "signing.py")
		self.assertTrue(filecmp.cmp(hub, erp, shallow=False), "connector/.../signing.py drifted from utils/signing.py")

	def test_sign_and_verify(self):
		s = load(os.path.join(REPO, "thinknxg_estate_marketplace", "utils", "signing.py"), "mp_signing")
		body = b'{"source":{"doctype":"RE Unit","name":"U-1"}}'
		sig = s.sign("secret", "POST", "/api/method/x", 1_700_000_000, "n1", body)
		self.assertTrue(s.verify("secret", sig, "POST", "/api/method/x", 1_700_000_000, "n1", body, now=1_700_000_010))
		# tampered body, wrong secret, other path, stale timestamp
		self.assertFalse(s.verify("secret", sig, "POST", "/api/method/x", 1_700_000_000, "n1", body + b" ", now=1_700_000_010))
		self.assertFalse(s.verify("other", sig, "POST", "/api/method/x", 1_700_000_000, "n1", body, now=1_700_000_010))
		self.assertFalse(s.verify("secret", sig, "POST", "/api/method/y", 1_700_000_000, "n1", body, now=1_700_000_010))
		self.assertFalse(s.verify("secret", sig, "POST", "/api/method/x", 1_700_000_000, "n1", body, now=1_700_001_000))

	def test_signed_headers_round_trip(self):
		s = load(os.path.join(REPO, "thinknxg_estate_marketplace", "utils", "signing.py"), "mp_signing2")
		body = b"{}"
		h = s.signed_headers("key", "secret", "POST", "https://hub.example/api/method/a?b=1", body, nonce="abc", now=1_700_000_000)
		values = {k.lower(): v for k, v in h.items()}
		sig = next(v for k, v in values.items() if k.endswith("signature"))
		ts = next(v for k, v in values.items() if k.endswith("timestamp"))
		self.assertTrue(s.verify("secret", sig, "POST", "/api/method/a", int(ts), "abc", body, now=1_700_000_001))


class TestSchemaDrift(unittest.TestCase):
	"""DocType JSON on disk must be exactly what scripts/generate_doctypes.py produces."""

	def check(self, script, app_root):
		gen = load(script, "gen_" + os.path.basename(app_root))
		drift = []
		scrub = getattr(gen, "scrub", None) or gen.hub.scrub
		build = gen.build
		for d in gen.DOCTYPES:
			if hasattr(gen, "MODULES"):
				module_folder = gen.MODULES[d["module"]]
			else:  # connector: a single module
				module_folder = gen.FOLDER
				d = {**d, "module": gen.MODULE, "permissions": d.get("permissions", [])}
			folder = os.path.join(app_root, gen.APP, module_folder, "doctype", scrub(d["name"]))
			path = os.path.join(folder, scrub(d["name"]) + ".json")
			if not os.path.exists(path):
				drift.append(f"missing {path}")
				continue
			on_disk = json.load(open(path, encoding="utf-8"))
			if on_disk != json.loads(json.dumps(build(d), sort_keys=True)):
				drift.append(d["name"])
		self.assertEqual(drift, [], "re-run the generator: " + ", ".join(drift))

	def test_marketplace(self):
		self.check(os.path.join(REPO, "scripts", "generate_doctypes.py"), REPO)

	def test_connector(self):
		self.check(os.path.join(REPO, "connector", "scripts", "generate_doctypes.py"), os.path.join(REPO, "connector"))


class TestMinorUnits(unittest.TestCase):
	def test_rounding(self):
		try:
			from thinknxg_estate_marketplace.services.payments import minor_units
		except ImportError:
			self.skipTest("frappe not importable")
		self.assertEqual(minor_units(19, "USD"), 1900)
		self.assertEqual(minor_units(0.1 + 0.2, "USD"), 30)
		self.assertEqual(minor_units(1.005, "USD"), 101)
		self.assertEqual(minor_units(12.345, "OMR"), 12350)  # 3-decimal: rounded to 0.01 then x1000
		self.assertEqual(minor_units(1500.4, "JPY"), 1500)
		self.assertEqual(minor_units(99.995, "INR"), 10000)


if __name__ == "__main__":
	unittest.main()
