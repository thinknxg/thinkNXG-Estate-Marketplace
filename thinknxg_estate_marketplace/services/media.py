"""Listing photos: uploads, remote fetch (ERP images), thumbnails, perceptual hashes.

Processing runs in the background: after a listing is saved with new photos a job is queued
(deduplicated per listing), and an hourly sweep catches anything missed. For each photo the job

- downloads remote images (http/https only, public addresses only, size and type limits), so the
  public site serves its own copy and never depends on, or reveals, the ERP site;
- writes a 480px thumbnail and a 1280px medium WebP next to the original;
- stores width, height and a 64-bit difference hash used to spot the same photo on other
  publishers' listings.
"""

import io
import ipaddress
import socket
from urllib.parse import urlparse

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe import _
from frappe.utils import cint, cstr

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
SIZES = {"thumbnail": 480, "medium": 1280}


def max_bytes():
	return (cint(frappe.db.get_single_value("Marketplace Settings", "max_image_mb")) or 10) * 1024 * 1024


def is_public_host(host):
	try:
		infos = socket.getaddrinfo(host, None)
	except socket.gaierror:
		return False
	for info in infos:
		ip = ipaddress.ip_address(info[4][0])
		if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
			if not frappe.conf.get("allow_private_image_hosts"):
				return False
	return True


def fetch_remote(url):
	"""Bytes of a remote image, refusing private networks, redirects to them, and oversize files."""
	import requests
	parsed = urlparse(url)
	if parsed.scheme not in ("http", "https") or not parsed.hostname or not is_public_host(parsed.hostname):
		raise ValueError("image address is not allowed")
	limit = max_bytes()
	with requests.get(url, stream=True, timeout=20, allow_redirects=False, headers={"User-Agent": "thinkNXG-Marketplace/1"}) as r:
		if r.is_redirect:
			target = r.headers.get("location", "")
			if not target:
				raise ValueError("bad redirect")
			return fetch_remote(requests.compat.urljoin(url, target))
		r.raise_for_status()
		ctype = cstr(r.headers.get("content-type")).split(";")[0].strip().lower()
		if ctype not in ALLOWED_TYPES:
			raise ValueError(f"not an image ({ctype})")
		data = b""
		for chunk in r.iter_content(64 * 1024):
			data += chunk
			if len(data) > limit:
				raise ValueError("image too large")
	return data


def dhash(image, size=8):
	gray = image.convert("L").resize((size + 1, size))
	pixels = list(gray.getdata())
	bits = 0
	for row in range(size):
		for col in range(size):
			left, right = pixels[row * (size + 1) + col], pixels[row * (size + 1) + col + 1]
			bits = (bits << 1) | (1 if left > right else 0)
	return f"{bits:016x}"


def _save_file(content, filename, doctype, docname, private=0):
	f = frappe.get_doc({"doctype": "File", "file_name": filename, "content": content, "is_private": private,
	                    "attached_to_doctype": doctype, "attached_to_name": docname})
	f.flags.ignore_permissions = True
	f.insert(ignore_permissions=True)
	return f.file_url


def _read_local(file_url):
	f = frappe.get_doc("File", {"file_url": file_url})
	return f.get_content()


def process_listing(listing, doctype="Marketplace Property Listing"):
	from PIL import Image, ImageOps

	doc = frappe.get_doc(doctype, listing)
	changed = False
	for row in doc.images or []:
		if row.processing_status == "Done" and row.thumbnail:
			continue
		try:
			if cstr(row.image).startswith(("http://", "https://")) and not cstr(row.image).startswith(
					frappe.utils.get_url()):
				raw = fetch_remote(row.image)
				ext = ".jpg"
				row.image = _save_file(raw, f"{doc.name}-{row.idx}{ext}", doctype, doc.name)
			else:
				raw = _read_local(row.image)
			img = Image.open(io.BytesIO(raw))
			img = ImageOps.exif_transpose(img)
			row.width, row.height = img.size
			row.phash = dhash(img)
			for field, width in SIZES.items():
				copy = img.convert("RGB")
				copy.thumbnail((width, width * 2))
				buf = io.BytesIO()
				copy.save(buf, "WEBP", quality=80)
				setattr(row, field, _save_file(buf.getvalue(), f"{doc.name}-{row.idx}-{field}.webp", doctype, doc.name))
			row.processing_status = "Done"
		except Exception as e:
			row.processing_status = "Failed"
			frappe.log_error(title="Marketplace: image processing failed", message=f"{doc.name} row {row.idx}: {e}")
		changed = True
	if changed:
		cover = next((i for i in doc.images if i.is_cover), doc.images[0] if doc.images else None)
		doc.flags.ignore_permissions = True
		doc.flags.mp_media_only = True
		doc.db_update_all()
		if cover:
			frappe.db.set_value(doctype, doc.name, "cover_image", cover.thumbnail or cover.image, update_modified=False)
		if doctype == "Marketplace Property Listing":
			from thinknxg_estate_marketplace.services import quality, search
			doc.reload()
			quality.assess(doc)
			frappe.db.set_value(doctype, doc.name, {"is_suspicious": doc.is_suspicious,
			                                        "suspicion_reasons": doc.suspicion_reasons}, update_modified=False)
			search.invalidate_cache()
	return changed


def queue(listing, doctype="Marketplace Property Listing"):
	frappe.enqueue("thinknxg_estate_marketplace.services.media.process_listing", queue="long", listing=listing,
	               doctype=doctype, job_id=f"mp_media_{listing}", deduplicate=True, enqueue_after_commit=True,
	               now=frappe.flags.in_test and not frappe.flags.mp_test_media_async)


def process_pending_images():
	for doctype in ("Marketplace Property Listing", "Marketplace Project"):
		parents = frappe.get_all("Marketplace Listing Image", filters={"parenttype": doctype,
		                                                               "processing_status": "Pending"},
		                         pluck="parent", distinct=True, limit=500)
		for parent in parents:
			process_listing(parent, doctype)
			db_commit()


def save_upload(doctype, docname, filedata, filename, kind="image", private=False):
	"""Store a portal upload attached to a record the caller already proved they own."""
	import os
	ext = os.path.splitext(cstr(filename).lower())[1]
	if kind == "image" and ext not in ALLOWED_EXT:
		frappe.throw(_("Upload a JPG, PNG, WebP or GIF image."))
	if kind == "document" and ext not in ALLOWED_EXT | {".pdf"}:
		frappe.throw(_("Upload a PDF or an image."))
	if len(filedata) > max_bytes():
		frappe.throw(_("The file is larger than {0} MB.").format(max_bytes() // 1024 // 1024))
	if kind == "image":
		from PIL import Image
		try:
			Image.open(io.BytesIO(filedata)).verify()
		except Exception:
			frappe.throw(_("The file is not a valid image."))
	safe = frappe.scrub(os.path.splitext(os.path.basename(cstr(filename)))[0])[:60] or "file"
	return _save_file(filedata, f"{safe}{ext}", doctype, docname, private=1 if private else 0)
