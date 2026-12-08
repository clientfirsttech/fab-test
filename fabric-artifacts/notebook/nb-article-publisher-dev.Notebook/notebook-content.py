# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# MARKDOWN ********************

# # Article publisher
# # This development notebook reads recent Microsoft product feeds and writes
# one CSV per article directly to the approved SharePoint document library.
# It does not use a Lakehouse. The code cells define the stages; the last
# cell authenticates and runs them in order.
# # The deployed identity, Key Vault secret reference and run ID are populated
# by the deployment script. Use a fresh run ID for each run; do not rerun
# the deployed notebook with an old ID. The current user-submitted workflow
# does not establish an unattended execution identity.

# CELL ********************

import base64
import csv
import hashlib
import io
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urlparse
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET


ARTICLE_FIELDS = (
    "ArticleId",
    "Blog",
    "Title",
    "Link",
    "PublishedUtc",
    "ContentStatus",
    "IngestedUtc",
    "ChunkIndex",
    "ChunkCount",
    "ContentSha256",
    "Content",
)
ARTICLE_METADATA = (
    "ArticleId",
    "Blog",
    "Title",
    "Link",
    "PublishedUtc",
    "ContentStatus",
    "IngestedUtc",
)
MAX_CELL_UNITS = 30000
FEEDS = (
    (
        "Power BI",
        "https://community.fabric.microsoft.com/oxcrx34285/rss/board?board.id=fbc_pbiupdatesblog",
        True,
    ),
    (
        "Fabric",
        "https://community.fabric.microsoft.com/oxcrx34285/rss/board?board.id=fbc_fabricupdatesblogs",
        True,
    ),
    (
        "Power Apps",
        "https://www.microsoft.com/en-us/power-platform/blog/power-apps/feed/",
        True,
    ),
    (
        "Power Automate",
        "https://www.microsoft.com/en-us/power-platform/blog/power-automate/feed/",
        True,
    ),
    (
        "SharePoint",
        "https://techcommunity.microsoft.com/t5/s/gxcuf89792/rss/board?board.id=SPBlog",
        True,
    ),
    (
        "Microsoft 365 Copilot",
        "https://www.microsoft.com/en-us/copilot/blog/feed/",
        True,
    ),
    (
        "Planner",
        "https://techcommunity.microsoft.com/t5/s/gxcuf89792/rss/board?board.id=PlannerBlog",
        True,
    ),
    ("Azure Gov", "https://devblogs.microsoft.com/azuregov/feed/", True),
    ("Power Platform Community Blog", "https://pnp.github.io/blog/index.xml", True),
    ("GitHub Copilot", "https://github.blog/feed/", True),
    ("Azure Dev Blog", "https://devblogs.microsoft.com/devops/feed/", True),
    ("Microsoft Foundry", "https://devblogs.microsoft.com/foundry/feed/", True),
)
REGISTERED_HOSTS = {urlparse(url).hostname for _, url, _ in FEEDS}
SITE_URL = "https://kerski.sharepoint.com/sites/blog-articles-poc"

# Deployment must render these non-secret values for an explicitly identified dev notebook.
publisher_tenant_id = "e704d214-b5b5-4799-af96-61fa2730c289"
publisher_application_client_id = "194bcc9f-e154-434c-92d9-b9b5ecfd1eb5"
publisher_execution_identity_object_id = "288a6513-8516-4dc9-a790-3706510efd7e"
publisher_key_vault_secret_uri = "https://kv-fabric-key-storage.vault.azure.net/secrets/sharepoint-probe-credential"
publisher_run_id = "redirects-20261129-b781fc7d04ab4f5c"
publisher_induce_failure = False
publisher_automatic_run_id = True


# MARKDOWN ********************

# ## Feed retrieval and parsing
# # Active entries in `FEEDS` define both the feed list and registered HTTPS
# hosts. Fetching enforces that host boundary on redirects, a response-size
# limit and a timeout. RSS and Atom entries are filtered by the 10-day UTC
# lookback and deduplicated by article ID, keeping the newest entry.
# Invalid feeds and entries are recorded as failures; article extraction
# failures, including recognized access challenges, produce `No content
# available` with a failed content status.

# CELL ********************


def require_registered_url(value: str, hosts: set[str]) -> str:
    parsed = urlparse(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.hostname.lower() not in hosts
        or parsed.username
        or parsed.password
        or parsed.fragment
        or parsed.port not in (None, 443)
    ):
        raise ValueError("URL is outside the registered HTTPS host boundary")
    return value


class PublicRedirect(HTTPRedirectHandler):
    max_redirections = 5

    def __init__(self, hosts: set[str]):
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_registered_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_public(url: str, hosts: set[str], *, limit: int = 8 * 1024 * 1024) -> bytes:
    require_registered_url(url, hosts)
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        },
    )
    with build_opener(PublicRedirect(hosts)).open(request, timeout=30) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise ValueError("HTTP response exceeded the size limit")
    return content


class InducedFeedFailure(OSError):
    pass


def fetch_for_run(url, hosts, *, induce_failure, fetch=fetch_public):
    if induce_failure and url == FEEDS[0][1]:
        raise InducedFeedFailure("controlled feed failure")
    return fetch(url, hosts)


def _utc_date(value: str) -> datetime:
    if not value:
        raise ValueError("feed entry has no publication date")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (ValueError, TypeError, IndexError):
            raise ValueError("feed entry has an invalid publication date") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_feed(
    value: bytes,
    blog: str,
    now: datetime,
    *,
    days_behind: int,
    errors: list | None = None,
) -> list:
    if now.tzinfo is None or days_behind < 0:
        raise ValueError(
            "feed cutoff requires an aware timestamp and nonnegative lookback"
        )
    try:
        root = ET.fromstring(value)
    except ET.ParseError:
        raise ValueError("feed XML is invalid") from None
    if root.tag == "rss":
        channels = root.findall("channel")
        if len(channels) != 1:
            raise ValueError("RSS feed must contain exactly one channel")
        entries = channels[0].findall("item")
        kind = "rss"
    elif root.tag == "{http://www.w3.org/2005/Atom}feed":
        entries = root.findall("{http://www.w3.org/2005/Atom}entry")
        kind = "atom"
    else:
        raise ValueError("response is not an RSS or Atom feed")
    rows = []
    cutoff = now.astimezone(timezone.utc) - timedelta(days=days_behind)
    for entry in entries:
        try:
            if kind == "rss":
                link = (entry.findtext("link") or "").strip()
                identity = (entry.findtext("guid") or "").strip()
                title = (entry.findtext("title") or "").strip()
                date = (
                    entry.findtext("pubDate")
                    or entry.findtext("{http://purl.org/dc/elements/1.1/}date")
                    or ""
                ).strip()
            else:
                ns = "{http://www.w3.org/2005/Atom}"
                links = entry.findall(ns + "link")
                link = next(
                    (
                        item.get("href", "").strip()
                        for item in links
                        if item.get("rel", "alternate") == "alternate"
                        and item.get("href")
                    ),
                    "",
                )
                identity = (entry.findtext(ns + "id") or "").strip()
                title = (entry.findtext(ns + "title") or "").strip()
                date = (
                    entry.findtext(ns + "published")
                    or entry.findtext(ns + "updated")
                    or ""
                ).strip()
            if not link:
                raise ValueError("feed entry has no article link")
            published = _utc_date(date)
            if published < cutoff:
                continue
            if not identity:
                identity = hashlib.sha256(f"{blog}|{link}".encode("utf-8")).hexdigest()
            rows.append(
                {
                    "ArticleId": identity,
                    "Blog": blog,
                    "Title": title or "No Title",
                    "Link": link,
                    "PublishedUtc": published.isoformat().replace("+00:00", "Z"),
                }
            )
        except ValueError as error:
            if errors is None:
                raise
            errors.append(
                {
                    "stage": "parse-entry",
                    "subject": blog,
                    "code": "invalid-entry",
                    "message": str(error),
                }
            )
    return rows


class _ArticleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._excluded = []
        self._in_title = False
        self.title_parts = []
        self.challenge_marker = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "form" and (attributes.get("id") or "").lower() == "challenge-form":
            self.challenge_marker = True
        if (
            tag == "script"
            and "/cdn-cgi/challenge-platform/" in (attributes.get("src") or "").lower()
        ):
            self.challenge_marker = True
        if tag in {"script", "style", "nav", "footer", "header"}:
            self._excluded.append(tag)

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self._in_title = False
        if self._excluded and self._excluded[-1] == tag.lower():
            self._excluded.pop()

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
        if self._excluded and self._excluded[-1] == "script" and "_cf_chl_opt" in data:
            self.challenge_marker = True
        if not self._excluded:
            self.parts.append(data)


class ArticleChallenge(ValueError):
    pass


def extract_html_text(value: bytes) -> str:
    parser = _ArticleText()
    parser.feed(value.decode("utf-8"))
    parser.close()
    text = " ".join(" ".join(parser.parts).split())
    title = " ".join(" ".join(parser.title_parts).split()).lower().rstrip(".! ")
    if parser.challenge_marker or (
        title == "just a moment"
        and any(
            phrase in text.lower()
            for phrase in (
                "verify you are human",
                "verifying you are human",
                "checking your browser",
                "enable javascript and cookies to continue",
            )
        )
    ):
        raise ArticleChallenge("article response is an access challenge")
    if not text:
        raise ValueError("article has no extractable text")
    return text


def _failure_code(error):
    if isinstance(error, ArticleChallenge):
        return "challenge-page"
    if isinstance(error, InducedFeedFailure):
        return "induced-failure"
    if isinstance(error, HTTPError):
        return f"http-{error.code}"
    if isinstance(error, OSError):
        return "network-failed"
    return "invalid-source"


def collect_entries(feeds, hosts, now, days_behind, failures, fetch=fetch_public):
    newest = {}
    for blog, url, active in feeds:
        if not active:
            continue
        try:
            entries = parse_feed(
                fetch(url, hosts), blog, now, days_behind=days_behind, errors=failures
            )
        except (OSError, ValueError) as error:
            failures.append(
                {
                    "stage": "feed",
                    "subject": blog,
                    "code": _failure_code(error),
                    "message": "Feed fetch or parsing failed",
                }
            )
            continue
        for entry in entries:
            previous = newest.get(entry["ArticleId"])
            if previous is None or datetime.fromisoformat(
                entry["PublishedUtc"].replace("Z", "+00:00")
            ) > datetime.fromisoformat(previous["PublishedUtc"].replace("Z", "+00:00")):
                newest[entry["ArticleId"]] = entry
    return list(newest.values())


def extract_article(entry, hosts, ingested_utc, failures, fetch=fetch_public):
    try:
        content = extract_html_text(fetch(entry["Link"], hosts))
    except (OSError, ValueError) as error:
        failures.append(
            {
                "stage": "article",
                "subject": article_filename(entry["ArticleId"]),
                "code": _failure_code(error),
                "message": "Article fetch or extraction failed",
            }
        )
        return {
            **entry,
            "IngestedUtc": ingested_utc,
            "ContentStatus": "failed",
            "Content": "No content available",
        }
    return {
        **entry,
        "IngestedUtc": ingested_utc,
        "ContentStatus": "success",
        "Content": content,
    }


# MARKDOWN ********************

# ## SharePoint authentication and target
# # The notebook checks its runtime identity, retrieves the application
# credential from Key Vault and obtains a Microsoft Graph token restricted
# to the configured site. It resolves the document library and verifies that
# `Articles` and `Failures` are distinct folders at its root.
# Graph errors are surfaced without exposing credentials or tokens.

# CELL ********************


class GraphError(RuntimeError):
    def __init__(self, status: int | None, method: str):
        self.status = status
        super().__init__(
            f"Microsoft Graph {method} failed with status {status if status is not None else 'network error'}"
        )


class _DownloadRedirect(HTTPRedirectHandler):
    def __init__(self, sharepoint_host):
        super().__init__()
        self.sharepoint_host = sharepoint_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        source = urlparse(req.full_url)
        if (
            req.get_method() != "GET"
            or source.scheme != "https"
            or source.netloc.lower() != "graph.microsoft.com"
            or not source.path.endswith(":/content")
        ):
            return None
        require_registered_url(newurl, {self.sharepoint_host})
        return Request(newurl, method="GET")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class NotebookGraphClient:
    def __init__(self, token: str, sharepoint_host: str):
        self._token = token
        self._host = sharepoint_host
        self._opener = build_opener(_DownloadRedirect(sharepoint_host))
        self._upload_opener = build_opener(_NoRedirect())

    def request(
        self, method: str, path: str, body: bytes | None = None, *, if_match=None
    ):
        parsed = urlparse(path)
        if (
            parsed.scheme
            or parsed.netloc
            or not parsed.path.startswith("/v1.0/")
            or "\\" in path
            or parsed.fragment
            or any(ord(char) < 32 for char in path)
        ):
            raise ValueError("Graph request is outside the approved origin")
        request = Request(
            f"https://graph.microsoft.com{path}", data=body, method=method
        )
        request.add_header("Authorization", f"Bearer {self._token}")
        if if_match is not None:
            request.add_header("If-Match", if_match)
        if body is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self._opener.open(request, timeout=30) as response:
                raw = response.read()
        except HTTPError as error:
            raise GraphError(error.code, method) from None
        except (URLError, TimeoutError):
            raise GraphError(None, method) from None
        if method == "GET" and parsed.path.endswith("/content"):
            return raw
        return json.loads(raw.decode("utf-8")) if raw else None

    def get(self, path: str):
        return self.request("GET", path)

    def delete(self, path: str, *, if_match: str):
        if not isinstance(if_match, str) or not re.fullmatch(
            r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"', if_match
        ):
            raise ValueError("Lock deletion requires an exact eTag")
        return self.request("DELETE", path, if_match=if_match)

    def post(self, path: str, body: dict):
        return self.request("POST", path, json.dumps(body).encode("utf-8"))

    def upload(self, upload_url: str, content: bytes):
        require_registered_url(upload_url, {self._host})
        if not content:
            raise ValueError("upload content must be nonempty")
        chunk_size = 10 * 1024 * 1024
        for start in range(0, len(content), chunk_size):
            chunk = content[start : start + chunk_size]
            request = Request(upload_url, data=chunk, method="PUT")
            request.add_header("Content-Type", "application/octet-stream")
            request.add_header(
                "Content-Range",
                f"bytes {start}-{start + len(chunk) - 1}/{len(content)}",
            )
            try:
                with self._upload_opener.open(request, timeout=60) as response:
                    result = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                raise GraphError(error.code, "upload") from None
            except (URLError, TimeoutError):
                raise GraphError(None, "upload") from None
        return result


def resolve_target(graph):
    site_url = urlparse(SITE_URL)
    site = graph.get(
        f"/v1.0/sites/{site_url.hostname}:{quote(site_url.path, safe='/')}"
    )
    if (
        not isinstance(site, dict)
        or not site.get("id")
        or site.get("webUrl", "").rstrip("/") != SITE_URL
    ):
        raise ValueError("resolved SharePoint site is outside the approved boundary")
    page = graph.get(f"/v1.0/sites/{quote(site['id'], safe='')}/drives")
    if (
        not isinstance(page, dict)
        or not isinstance(page.get("value"), list)
        or page.get("@odata.nextLink")
    ):
        raise ValueError("SharePoint drive listing is incomplete")
    drives = {
        drive["id"]
        for drive in page["value"]
        if isinstance(drive, dict)
        and drive.get("name") == "Documents"
        and drive.get("id")
    }
    if len(drives) != 1:
        raise ValueError("SharePoint document drive is ambiguous")
    drive_id = drives.pop()
    root_path = f"/v1.0/drives/{quote(drive_id, safe='')}/root"
    root = graph.get(root_path)
    if (
        not isinstance(root, dict)
        or not root.get("id")
        or not isinstance(root.get("folder"), dict)
    ):
        raise ValueError("document drive root is invalid")
    folders = {}
    for name in ("Articles", "Failures"):
        folder = graph.get(f"{root_path}:/{name}")
        if (
            not isinstance(folder, dict)
            or not folder.get("id")
            or folder.get("name") != name
            or not isinstance(folder.get("folder"), dict)
            or not isinstance(folder.get("parentReference"), dict)
            or folder["parentReference"].get("id") != root["id"]
        ):
            raise ValueError(
                f"{name} folder is outside the approved document drive root"
            )
        folders[name] = folder["id"]
    if folders["Articles"] == folders["Failures"]:
        raise ValueError("SharePoint article and failure folders are not distinct")
    return {
        "siteId": site["id"],
        "driveId": drive_id,
        "articleFolderId": folders["Articles"],
        "failureFolderId": folders["Failures"],
    }


def _token_claims(token):
    try:
        encoded = token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
    except (ValueError, IndexError, UnicodeDecodeError):
        raise ValueError("token claims are invalid") from None
    if not isinstance(claims, dict):
        raise ValueError("token claims are invalid")
    return claims


def acquire_token(credentials, tenant_id, application_id, execution_id, secret_uri):
    if not tenant_id or not application_id or not execution_id:
        raise ValueError("notebook identity configuration is incomplete")
    uri = urlparse(secret_uri)
    parts = uri.path.strip("/").split("/")
    if (
        uri.scheme != "https"
        or not uri.hostname
        or not uri.hostname.endswith(".vault.azure.net")
        or uri.username
        or uri.password
        or uri.port not in (None, 443)
        or uri.query
        or uri.fragment
        or len(parts) != 2
        or parts[0] != "secrets"
        or not parts[1]
    ):
        raise ValueError("Key Vault secret reference is invalid")
    runtime = _token_claims(credentials.getToken("keyvault"))
    if runtime.get("tid") != tenant_id or runtime.get("oid") != execution_id:
        raise ValueError("notebook runtime identity does not match approved identity")
    secret = credentials.getSecret(f"https://{uri.hostname}/", parts[1])
    form = urlencode(
        {
            "client_id": application_id,
            "client_secret": secret,
            "grant_type": "client_credentials",
            "scope": "https://graph.microsoft.com/.default",
        }
    ).encode("utf-8")
    request = Request(
        f"https://login.microsoftonline.com/{quote(tenant_id, safe='')}/oauth2/v2.0/token",
        data=form,
        method="POST",
    )
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with build_opener(_NoRedirect()).open(request, timeout=30) as response:
            data = json.loads(response.read())
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise ValueError("app token acquisition failed") from None
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str):
        raise ValueError("app token response is invalid")
    claims = _token_claims(token)
    if (
        claims.get("tid") != tenant_id
        or (claims.get("appid") or claims.get("azp")) != application_id
        or claims.get("aud") != "https://graph.microsoft.com"
        or claims.get("roles") != ["Sites.Selected"]
    ):
        raise ValueError(
            "app token identity or scope differs from the approved configuration"
        )
    return token


# MARKDOWN ********************

# ## Article CSV format
# # Each article has a deterministic filename derived from its article ID.
# CSV rows repeat article metadata and contain ordered content chunks of at
# most 30,000 UTF-16 code units. A SHA-256 hash verifies reconstructed text.
# Missing metadata, invalid chunks and spreadsheet formula-like cells are
# rejected instead of silently publishing unsafe or incomplete files.

# CELL ********************


def article_filename(article_id: str) -> str:
    if not isinstance(article_id, str) or not article_id.strip():
        raise ValueError("article ID must be nonempty")
    return f"Article-{hashlib.sha256(article_id.encode('utf-8')).hexdigest()}.csv"


def _chunks(text: str):
    if not isinstance(text, str) or not text:
        raise ValueError("article content must be nonempty")
    start = 0
    while start < len(text):
        end = start
        units = 0
        whitespace_end = None
        while end < len(text):
            units += len(text[end].encode("utf-16-le")) // 2
            if units > MAX_CELL_UNITS:
                break
            end += 1
            if text[end - 1].isspace():
                whitespace_end = end
        if end < len(text) and whitespace_end is not None:
            end = whitespace_end
        yield text[start:end]
        start = end


def _validate_metadata(article: dict) -> None:
    for key in ARTICLE_METADATA:
        value = article.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value.encode("utf-16-le")) // 2 > MAX_CELL_UNITS
        ):
            raise ValueError(f"article metadata {key} is missing or too long")
    if article["ContentStatus"] not in {"success", "failed"}:
        raise ValueError("article content status is invalid")


class UnsafeCsvCell(ValueError):
    pass


def _validate_csv_cells(values) -> None:
    if any(
        value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")) for value in values
    ):
        raise UnsafeCsvCell("CSV cell begins with a spreadsheet formula character")


def build_article_csv(article: dict) -> bytes:
    _validate_metadata(article)
    article_filename(article["ArticleId"])
    content = article.get("Content")
    chunks = list(_chunks(content))
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=ARTICLE_FIELDS, lineterminator="\n")
    writer.writeheader()
    for index, chunk in enumerate(chunks, 1):
        _validate_csv_cells([*(article[key] for key in ARTICLE_METADATA), chunk])
        writer.writerow(
            {
                **{key: article[key] for key in ARTICLE_METADATA},
                "ChunkIndex": index,
                "ChunkCount": len(chunks),
                "ContentSha256": digest,
                "Content": chunk,
            }
        )
    return stream.getvalue().encode("utf-8")


def validate_article_csv(value: bytes, article_id: str) -> dict:
    article_filename(article_id)
    try:
        reader = csv.DictReader(
            io.StringIO(value.decode("utf-8"), newline=""), strict=True
        )
        if tuple(reader.fieldnames or ()) != ARTICLE_FIELDS:
            raise ValueError("article CSV columns do not match the contract")
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError("article CSV is invalid") from error
    if not rows:
        raise ValueError("article CSV has no chunks")
    first = rows[0]
    _validate_metadata(first)
    if first["ArticleId"] != article_id:
        raise ValueError("article CSV identity differs from requested article")
    for index, row in enumerate(rows, 1):
        if (
            None in row
            or any(not isinstance(row.get(key), str) for key in ARTICLE_FIELDS)
            or any(
                row[key] != first[key] or not row[key].strip()
                for key in ARTICLE_METADATA
            )
            or row["ChunkIndex"] != str(index)
            or row["ChunkCount"] != str(len(rows))
            or row["ContentSha256"] != first["ContentSha256"]
            or len(row["Content"].encode("utf-16-le")) // 2 > MAX_CELL_UNITS
        ):
            raise ValueError("article CSV chunk or metadata is invalid")
        _validate_csv_cells(row[key] for key in ARTICLE_FIELDS)
    content = "".join(row["Content"] for row in rows)
    if (
        not content
        or hashlib.sha256(content.encode("utf-8")).hexdigest() != first["ContentSha256"]
    ):
        raise ValueError("article CSV content hash does not match")
    if first["ContentStatus"] == "failed" and content != "No content available":
        raise ValueError("failed article content differs from the fallback contract")
    return {**{key: first[key] for key in ARTICLE_METADATA}, "Content": content}


# MARKDOWN ********************

# ## Idempotent publication and readback
# # Before publishing, the notebook reads and validates any existing file's
# identity, contents and stable SharePoint metadata. It keeps valid existing
# files unchanged. New files use a fail-on-conflict upload and are read
# back and verified; an unrelated or invalid file is never overwritten.
# Existing fallback files are reported for recovery, not repaired here.

# CELL ********************


def _validate_item(item: dict, drive_id: str, folder_id: str, name: str) -> None:
    if not isinstance(item, dict):
        raise ValueError("SharePoint item metadata is invalid")
    parent = item.get("parentReference")
    if (
        not isinstance(item.get("id"), str)
        or not item["id"]
        or item.get("name") != name
        or not isinstance(item.get("file"), dict)
        or not isinstance(parent, dict)
        or parent.get("id") != folder_id
        or (parent.get("driveId") is not None and parent["driveId"] != drive_id)
    ):
        raise ValueError("SharePoint item identity, name, or folder is incorrect")


def _article_path(drive_id: str, folder_id: str, article_id: str) -> str:
    folder_path = (
        f"/v1.0/drives/{quote(drive_id, safe='')}/items/{quote(folder_id, safe='')}"
    )
    return f"{folder_path}:/{quote(article_filename(article_id), safe='')}"


def read_article(graph, drive_id: str, folder_id: str, article_id: str):
    name = article_filename(article_id)
    path = _article_path(drive_id, folder_id, article_id)
    try:
        metadata = graph.get(path)
    except GraphError as error:
        if error.status != 404:
            raise
        return None
    _validate_item(metadata, drive_id, folder_id, name)
    content = graph.get(f"{path}:/content")
    after = graph.get(path)
    _validate_item(after, drive_id, folder_id, name)
    if (
        not isinstance(content, bytes)
        or after["id"] != metadata["id"]
        or not metadata.get("eTag")
        or after.get("eTag") != metadata["eTag"]
        or metadata.get("size") != len(content)
    ):
        raise ValueError("article readback does not match the intended item")
    article = validate_article_csv(content, article_id)
    return {
        "itemId": metadata["id"],
        "name": name,
        "size": len(content),
        "eTag": metadata["eTag"],
        "article": article,
        "bytes": content,
    }


def publish_article(graph, drive_id: str, folder_id: str, article: dict) -> dict:
    name = article_filename(article["ArticleId"])
    path = _article_path(drive_id, folder_id, article["ArticleId"])
    existing = read_article(graph, drive_id, folder_id, article["ArticleId"])
    status = "existing"
    expected = None
    if existing is None:
        expected = build_article_csv(article)
        try:
            session = graph.post(
                f"{path}:/createUploadSession",
                {
                    "item": {"@microsoft.graph.conflictBehavior": "fail", "name": name},
                },
            )
            if not isinstance(session, dict) or not isinstance(
                session.get("uploadUrl"), str
            ):
                raise ValueError("SharePoint upload session is invalid")
            uploaded = graph.upload(session["uploadUrl"], expected)
        except GraphError as error:
            if error.status != 409:
                raise
            existing = read_article(graph, drive_id, folder_id, article["ArticleId"])
            if existing is None:
                raise ValueError("conflicting article is not visible") from None
        else:
            _validate_item(uploaded, drive_id, folder_id, name)
            existing = read_article(graph, drive_id, folder_id, article["ArticleId"])
            if (
                existing is None
                or existing["itemId"] != uploaded["id"]
                or existing["bytes"] != expected
            ):
                raise ValueError("uploaded article readback does not match")
            status = "created"
    return {
        "status": status,
        "contentStatus": existing["article"]["ContentStatus"],
        **{key: existing[key] for key in ("itemId", "name", "size", "eTag")},
    }


# MARKDOWN ********************

# ## Failures and workflow
# # The workflow collects feed entries, checks for existing articles, extracts
# and publishes new articles, and counts created and existing files.
# Feed, article and publication failures are isolated and written to a
# run-specific CSV in `Failures`. If the log cannot be written and verified,
# or all active feeds fail, the run fails. Transient HTTP failures are not
# retried within the run.

# CELL ********************


def write_failure_log(graph, drive_id, folder_id, run_id, now, failures):
    if (
        not run_id
        or len(run_id) > 64
        or any(
            c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
            for c in run_id
        )
    ):
        raise ValueError("invalid run ID")
    name = f"Failures-{run_id}.csv"
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("RunId", "TimeUtc", "Stage", "Subject", "Code", "Message"))
    timestamp = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    for failure in failures:
        writer.writerow(
            (
                run_id,
                timestamp,
                failure["stage"],
                failure["subject"],
                failure["code"],
                failure["message"],
            )
        )
    data = output.getvalue().encode("utf-8")
    folder_path = (
        f"/v1.0/drives/{quote(drive_id, safe='')}/items/{quote(folder_id, safe='')}"
    )
    path = f"{folder_path}:/{quote(name, safe='')}"
    session = graph.post(
        f"{path}:/createUploadSession",
        {
            "item": {"@microsoft.graph.conflictBehavior": "fail", "name": name},
        },
    )
    if not isinstance(session, dict) or not isinstance(session.get("uploadUrl"), str):
        raise ValueError("failure log upload session is invalid")
    uploaded = graph.upload(session["uploadUrl"], data)
    _validate_item(uploaded, drive_id, folder_id, name)
    metadata = graph.get(path)
    _validate_item(metadata, drive_id, folder_id, name)
    readback = graph.get(f"{path}:/content")
    after = graph.get(path)
    _validate_item(after, drive_id, folder_id, name)
    if (
        metadata["id"] != uploaded["id"]
        or after["id"] != metadata["id"]
        or not metadata.get("eTag")
        or after.get("eTag") != metadata["eTag"]
        or metadata.get("size") != len(data)
        or readback != data
    ):
        raise ValueError("failure log readback does not match")
    return {
        "itemId": metadata["id"],
        "name": name,
        "size": len(data),
        "eTag": metadata["eTag"],
    }


def _record_existing_fallback(entry, failures):
    failures.append(
        {
            "stage": "article",
            "subject": article_filename(entry["ArticleId"]),
            "code": "existing-fallback",
            "message": "Existing article requires recovery",
        }
    )


def resolve_run_id(configured_run_id, *, automatic):
    if automatic:
        return f"scheduled-{uuid.uuid4().hex}"
    return configured_run_id


def run_workflow(
    graph,
    drive_id,
    article_folder_id,
    failure_folder_id,
    run_id,
    now,
    feeds=FEEDS,
    hosts=REGISTERED_HOSTS,
    *,
    days_behind=10,
    fetch=fetch_public,
):
    if (
        now.tzinfo is None
        or not run_id
        or len(run_id) > 64
        or any(
            c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
            for c in run_id
        )
    ):
        raise ValueError("run context is invalid")
    failures = []
    counts = {"created": 0, "existing": 0}
    feeds = tuple(feeds)
    active_feed_count = sum(1 for _, _, active in feeds if active)
    entries = collect_entries(feeds, hosts, now, days_behind, failures, fetch)
    all_feeds_failed = (
        active_feed_count > 0
        and sum(failure["stage"] == "feed" for failure in failures) == active_feed_count
    )
    timestamp = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    for entry in entries:
        try:
            existing = read_article(
                graph, drive_id, article_folder_id, entry["ArticleId"]
            )
            if existing is not None:
                counts["existing"] += 1
                if existing["article"]["ContentStatus"] != "success":
                    _record_existing_fallback(entry, failures)
                continue
            article = extract_article(entry, hosts, timestamp, failures, fetch)
            result = publish_article(graph, drive_id, article_folder_id, article)
            counts[result["status"]] += 1
            if result["status"] == "existing" and result["contentStatus"] != "success":
                _record_existing_fallback(entry, failures)
        except (GraphError, ValueError) as error:
            if isinstance(error, GraphError) and error.status is not None:
                code = f"graph-{error.status}"
            elif isinstance(error, UnsafeCsvCell):
                code = "unsafe-csv-cell"
            else:
                code = "publication-failed"
            failures.append(
                {
                    "stage": "publish",
                    "subject": article_filename(entry["ArticleId"]),
                    "code": code,
                    "message": "Article publication or verification failed",
                }
            )
    if failures:
        write_failure_log(graph, drive_id, failure_folder_id, run_id, now, failures)
    if all_feeds_failed:
        raise RuntimeError("All active feeds failed; failure report was verified")
    return {**counts, "failed": len(failures)}


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Run the publisher
# # This final cell obtains the approved credentials, resolves the target,
# executes the workflow and prints the run ID, target IDs and result counts.
# It writes to SharePoint; defining the helper cells above does not publish
# articles. Automatic runs generate fresh IDs. A fail-on-conflict file
# in Failures serializes publishers; release uses its verified item ID and eTag.
# An interrupted run leaves the lock in place for verified operator recovery.

# CELL ********************

PUBLISHER_LOCK_NAME = "ArticlePublisher.lock"


def run_publisher(
    graph, drive_id, article_folder_id, failure_folder_id, run_id, now, **kwargs
):
    path = f"/v1.0/drives/{quote(drive_id, safe='')}/items/{quote(failure_folder_id, safe='')}"
    try:
        lock = graph.post(
            f"{path}/children",
            {
                "name": PUBLISHER_LOCK_NAME,
                "file": {},
                "@microsoft.graph.conflictBehavior": "fail",
            },
        )
    except GraphError as error:
        if error.status == 409:
            raise RuntimeError(
                "Publication blocked: another publisher run owns the lock; inspect interrupted runs before recovery"
            ) from None
        raise
    if (
        not isinstance(lock, dict)
        or not isinstance(lock.get("id"), str)
        or not lock["id"]
        or lock.get("name") != PUBLISHER_LOCK_NAME
        or not isinstance(lock.get("file"), dict)
        or "folder" in lock
        or lock.get("size") != 0
        or not isinstance(lock.get("eTag"), str)
        or not re.fullmatch(r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"', lock["eTag"])
        or not isinstance(lock.get("parentReference"), dict)
        or lock.get("parentReference", {}).get("id") != failure_folder_id
        or lock.get("parentReference", {}).get("driveId") != drive_id
    ):
        raise ValueError(
            "Publisher lock creation could not be verified; inspect before recovery"
        )
    lock_path = (
        f"/v1.0/drives/{quote(drive_id, safe='')}/items/{quote(lock['id'], safe='')}"
    )
    readback = graph.get(lock_path)
    if (
        not isinstance(readback, dict)
        or readback.get("id") != lock["id"]
        or readback.get("name") != PUBLISHER_LOCK_NAME
        or not isinstance(readback.get("file"), dict)
        or "folder" in readback
        or readback.get("size") != 0
        or not isinstance(readback.get("eTag"), str)
        or not re.fullmatch(r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"', readback["eTag"])
        or not isinstance(readback.get("parentReference"), dict)
        or readback["parentReference"].get("id") != failure_folder_id
        or readback["parentReference"].get("driveId") != drive_id
    ):
        raise ValueError("Publisher lock changed before execution")
    try:
        return run_workflow(
            graph, drive_id, article_folder_id, failure_folder_id, run_id, now, **kwargs
        )
    finally:
        graph.delete(lock_path, if_match=readback["eTag"])
        try:
            graph.get(lock_path)
        except GraphError as error:
            if error.status != 404:
                raise
        else:
            raise ValueError("Publisher lock release was not verified")


if __name__ == "__main__":
    run_id = resolve_run_id(publisher_run_id, automatic=publisher_automatic_run_id)
    token = acquire_token(
        notebookutils.credentials,  # noqa: F821 - injected by the Fabric runtime
        publisher_tenant_id,
        publisher_application_client_id,
        publisher_execution_identity_object_id,
        publisher_key_vault_secret_uri,
    )
    graph = NotebookGraphClient(token, urlparse(SITE_URL).hostname)
    target = resolve_target(graph)
    result = run_publisher(
        graph,
        target["driveId"],
        target["articleFolderId"],
        target["failureFolderId"],
        run_id,
        datetime.now(timezone.utc),
        fetch=lambda url, hosts: fetch_for_run(
            url, hosts, induce_failure=publisher_induce_failure
        ),
    )
    print(
        json.dumps(
            {"runId": run_id, "target": target, "result": result},
            sort_keys=True,
        )
    )

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
