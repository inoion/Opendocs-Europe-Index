"""Identify a file type from its bytes, using small sample files built in memory.

Run from the project root: python scripts/sniff_bytes.py"""
import io, zipfile, sys
sys.path.insert(0, ".")
from src.verify_stratified import sniff
def odf():
    b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
    z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet")
    z.writestr("content.xml", "<x/>"); z.close(); return b.getvalue()
def odf_mimetype_not_first():
    b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
    z.writestr("content.xml", "<x/>" * 500)   # real export: big entry first
    z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet"); z.close(); return b.getvalue()
def ooxml():
    b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
    z.writestr("[Content_Types].xml", "<Types/>"); z.writestr("word/document.xml", "<w/>"); z.close(); return b.getvalue()
samples = {
 "budget.ods (spec-compliant ODF)": odf(),
 "izvoz.ods (mimetype not first)": odf_mimetype_not_first(),
 "report.docx": ooxml(),
 "minutes.doc": bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 504,
 "dead-link.odt (server sends HTML)": b"<!DOCTYPE html><html><body>404</body></html>",
}
for name, body in samples.items():
    print(f"{name:36} first bytes {body[:8].hex(' ')}  ->  {sniff(body)}")
