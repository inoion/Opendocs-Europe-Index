"""Document-link classification and HTML link extraction."""
import re
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, unquote

import tldextract
from selectolax.lexbor import LexborHTMLParser as HTMLParser

FORMAT = {
    "odt": "ODF", "ods": "ODF", "odp": "ODF",
    "docx": "OOXML", "xlsx": "OOXML", "pptx": "OOXML",
    "doc": "legacy", "xls": "legacy", "ppt": "legacy",
    "pdf": "PDF",
}
OTHER = {"csv", "rtf", "zip", "txt", "xml", "json", "odg", "odf", "fodt", "fods", "docm", "xlsm",
         "pptm", "dotx", "xltx", "potx", "dot", "xlt", "pps", "ppsx", "7z", "rar", "epub", "ott",
         "ots", "otp", "tsv", "xsd", "kml", "kmz", "geojson", "shp"}
# Extensions that are not HTML pages (excluded from page sampling).
NON_PAGE = set(FORMAT) | OTHER | {"jpg", "jpeg", "png", "gif", "svg", "webp", "mp3", "mp4", "avi",
                                  "mov", "wmv", "ico", "css", "js", "woff", "woff2", "ttf", "eot",
                                  "bmp", "tif", "tiff", "exe", "msi", "dmg", "gz", "tar", "ics", "vcf"}
# Path patterns that look like a download endpoint without an extension -> "unknown".
DOWNLOAD_HINT = re.compile(
    r"(download|getfile|get_file|file\.php|attachment|/blob/|/(documents?|dokumente?)/\d+|"
    r"/files?/\d+|/dl/|showfile|openfile|telecharg|fetchfile|getdocument|docid=|fileid=)", re.I)
SCRIPT_EXT = {"php", "aspx", "asp", "jsp", "cfm", "do", "ashx", "axd", "cgi", "html", "htm", "jspx", "pl"}
FILE_PARAMS = ("filename", "file", "fname", "name", "f")

_ext_re = re.compile(r"\.([a-z0-9]{2,5})$", re.I)
_tld = tldextract.TLDExtract(suffix_list_urls=())  # bundled snapshot: deterministic, offline


def registrable(host: str) -> str:
    e = _tld(host or "")
    return f"{e.domain}.{e.suffix}".lower() if e.suffix else (host or "").lower()


def ext_of(url: str) -> str | None:
    p = urlsplit(url)
    m = _ext_re.search(unquote(p.path).rstrip("/"))
    path_ext = m.group(1).lower() if m else None
    if path_ext and path_ext not in SCRIPT_EXT:
        return path_ext
    for k, v in parse_qsl(p.query, keep_blank_values=True):
        if k.lower() in FILE_PARAMS:
            m = _ext_re.search(unquote(v).strip())
            if m:
                return m.group(1).lower()
    return path_ext


def classify(url: str):
    """Returns (ext, format_group) or None if not a document link.
    format_group in ODF|OOXML|legacy|PDF|other|unknown."""
    ext = ext_of(url)
    if ext in FORMAT:
        return ext, FORMAT[ext]
    if ext in OTHER:
        return ext, "other"
    if ext is None or ext in SCRIPT_EXT - {"html", "htm"}:
        p = urlsplit(url)
        if DOWNLOAD_HINT.search(p.path + ("?" + p.query if p.query else "")):
            return ext or "", "unknown"
    return None


def normalise(url: str) -> str:
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    path = p.path or "/"
    q = "&".join(f"{k}={v}" for k, v in sorted(parse_qsl(p.query, keep_blank_values=True)))
    return urlunsplit(("https", host + port, path, q, ""))


def is_page_url(url: str) -> bool:
    e = ext_of(url)
    return e is None or e not in NON_PAGE


MIME_EXT = {
    "application/vnd.oasis.opendocument.text": "odt", "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp", "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/msword": "doc", "application/vnd.ms-excel": "xls", "application/vnd.ms-powerpoint": "ppt",
}
_DOCX = "odt|ods|odp|docx|xlsx|pptx|doc|xls|ppt|pdf"
_hint_name = re.compile(r"[\w\-\u200b)\]]\.(" + _DOCX + r")\b", re.I)
_hint_fmt = re.compile(r"\b(?:format|typ|type|formaat|formato|dateityp)\s*[:=]?\s*\.?(" + _DOCX + r")\b", re.I)
_hint_paren = re.compile(r"[(\[]\s*\.?(" + _DOCX + r")\b", re.I)


def anchor_hint(a) -> str | None:
    """File type suggested by the anchor's own markup (not its URL)."""
    attrs = a.attributes
    dl = attrs.get("download")
    if dl:
        m = _ext_re.search(dl.strip())
        if m and m.group(1).lower() in FORMAT:
            return m.group(1).lower()
    t = (attrs.get("type") or "").split(";")[0].strip().lower()
    if t in MIME_EXT:
        return MIME_EXT[t]
    text = " ".join(filter(None, [a.text(separator=" ") or "", attrs.get("aria-label") or "",
                                  attrs.get("title") or ""]))[:600]
    for rx in (_hint_name, _hint_fmt, _hint_paren):
        m = rx.search(text)
        if m:
            return m.group(1).lower()
    return None


def extract_links(html: bytes | str, page_url: str):
    """Return list of (absolute http(s) URL, anchor_hint_ext) from <a href>. Raises on parse failure."""
    tree = HTMLParser(html if isinstance(html, str) else html.decode("utf-8", "replace"))
    base = page_url
    b = tree.css_first("base[href]")
    if b is not None:
        base = urljoin(page_url, b.attributes.get("href") or "")
    out = []
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        try:
            u = urljoin(base, href)
        except ValueError:
            continue
        if u.startswith(("http://", "https://")):
            out.append((u.split("#", 1)[0], anchor_hint(a)))
    return out
