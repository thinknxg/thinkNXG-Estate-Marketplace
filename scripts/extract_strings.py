#!/usr/bin/env python3
"""Collect translatable strings (_("...") in Python and Jinja, __("...") in JS) into locale/main.pot
and merge them into each locale/<lang>.po, keeping existing translations.

    python3 scripts/extract_strings.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "thinknxg_estate_marketplace")
NEXT = re.compile(r"""\s*(["'])((?:\\.|(?!\1).)*)\1""")
PAT = re.compile(r"""(?<![\w.])_{1,2}\(\s*(["'])((?:\\.|(?!\1).)*)\1""")


def collect():
	found = {}
	for base, _dirs, files in os.walk(ROOT):
		if "/tests" in base or "/vendor" in base:
			continue
		for f in files:
			if not f.endswith((".py", ".html", ".js")):
				continue
			path = os.path.join(base, f)
			text = open(path, encoding="utf-8").read()
			for m in PAT.finditer(text):
				s = m.group(2)
				pos = m.end()
				while True:  # implicit concatenation: _("part one " "part two")
					nxt = NEXT.match(text, pos)
					if not nxt:
						break
					s += nxt.group(2)
					pos = nxt.end()
				s = s.replace("\\'", "'").replace('\\"', '"')
				if s.strip() and "{{" not in s:
					found.setdefault(s, os.path.relpath(path, ROOT + "/.."))
	# Select options and labels of the DocTypes shown on the public site are translated at render time
	# with _(value), so they never appear as string literals.
	import json
	for base, _dirs, files in os.walk(ROOT):
		for f in files:
			if not f.endswith(".json") or os.path.basename(base) != f[:-5]:
				continue
			path = os.path.join(base, f)
			meta = json.load(open(path, encoding="utf-8"))
			if meta.get("doctype") != "DocType" or meta.get("module") not in PUBLIC_MODULES:
				continue
			for df in meta.get("fields", []):
				if df.get("fieldtype") == "Select":
					for opt in (df.get("options") or "").split("\n"):
						if opt.strip():
							found.setdefault(opt.strip(), os.path.relpath(path, ROOT + "/.."))
	for word in ("yearly", "monthly", "weekly", "nightly", "for sale", "for rent", "commercial", "Buy", "Rent", "Commercial", "All",
	             "Find your next property, anywhere.", "Most popular"):
		found.setdefault(word, "thinknxg_estate_marketplace/services/i18n.py")
	return found


PUBLIC_MODULES = {"Marketplace Core", "Marketplace Accounts", "Marketplace Subscriptions", "Marketplace Leads"}


def esc(s):
	return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def read_po(path):
	out, msgid = {}, None
	if not os.path.exists(path):
		return out
	for line in open(path, encoding="utf-8"):
		if line.startswith('msgid "'):
			msgid = bytes(line[7:-2], "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
		elif line.startswith('msgstr "') and msgid is not None:
			out[msgid] = bytes(line[8:-2], "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
			msgid = None
	return out


HEADER = '''# {title}
# Copyright (C) 2026 Kreatao
msgid ""
msgstr ""
"Project-Id-Version: thinkNXG Estate Marketplace 1.0\\n"
"Language: {lang}\\n"
"MIME-Version: 1.0\\n"
"Content-Type: text/plain; charset=utf-8\\n"
"Content-Transfer-Encoding: 8bit\\n"

'''


def write(path, strings, lang, translations=None):
	with open(path, "w", encoding="utf-8") as fh:
		fh.write(HEADER.format(title="thinkNXG Estate Marketplace translations", lang=lang))
		for s, src in sorted(strings.items(), key=lambda kv: kv[0].lower()):
			fh.write(f"#: {src}\nmsgid \"{esc(s)}\"\nmsgstr \"{esc((translations or {}).get(s, ''))}\"\n\n")


if __name__ == "__main__":
	strings = collect()
	locale = os.path.join(ROOT, "locale")
	os.makedirs(locale, exist_ok=True)
	write(os.path.join(locale, "main.pot"), strings, "")
	for lang in sys.argv[1:] or ["ar"]:
		po = os.path.join(locale, f"{lang}.po")
		existing = read_po(po)
		if lang == "ar":
			sys.path.insert(0, os.path.dirname(__file__))
			from ar_translations import AR
			existing = {**AR, **{k: v for k, v in existing.items() if v}}
		write(po, strings, lang, existing)
	done = read_po(os.path.join(locale, "ar.po"))
	print(f"{len(strings)} strings; ar translated: {sum(1 for s in strings if done.get(s))}")
