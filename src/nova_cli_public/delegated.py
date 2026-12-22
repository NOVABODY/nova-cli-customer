"""Native read-only browser authorization using the existing client and keyring."""

from __future__ import annotations

import base64
import getpass
import hashlib
import secrets
import socket
import sys
import threading
import time
import warnings
import webbrowser
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qsl, urlencode, urlsplit

from nova_cli_public.errors import AuthError, TokenStoreUnavailable, UsageError
from nova_cli_public.locking import profile_lock
from nova_cli_public.read_routes import READ_POST_ROUTES, READ_ROUTES
from nova_cli_public.shop_ratings import GRANTS as RATING_GRANTS
from nova_cli_public.write_routes import WRITE_ROUTES

CLIENT_ID = "nova-cli"


def issuer(profile):
    parsed = urlsplit(profile.api)
    host = parsed.hostname or ""
    authority = f"[{host}]" if ":" in host else host
    if parsed.port not in (None, 443):
        authority += f":{parsed.port}"
    origin = "https://" + authority
    if (
        profile.token_store != "keyring"
        or not host
        or parsed.scheme != "https"
        or profile.api != origin + "/api"
    ):
        raise UsageError(
            "Delegated login requires --token-store keyring and a canonical HTTPS /api URL."
        )
    return origin


def credential_profile(profile):
    # Separate from password/service entries, bound to the fixed client, issuer and API resource.
    binding = hashlib.sha256((issuer(profile) + "/api\0" + CLIENT_ID).encode()).hexdigest()
    return replace(profile, name=profile.name + "#delegated:" + binding)


def _read(client):
    try:
        return client.token_store.get_refresh_token(credential_profile(client.profile))
    except Exception:  # noqa: BLE001 - OAuth/store errors must not expose credentials
        raise TokenStoreUnavailable(
            "Could not read delegated credentials. Unlock the OS credential store."
        ) from None


def _delete(client):
    # Strict read/delete/read: legacy cleanup deliberately tolerates an unreadable keychain.
    client.token_store.delete_refresh_token_strict(credential_profile(client.profile))


def _token(client, fields, previous=None):
    fields.update(client_id=CLIENT_ID, resource=issuer(client.profile) + "/api")
    try:
        body = client._send(
            "POST",
            "/oauth/token",
            raw_body=urlencode(fields).encode(),
            raw_content_type="application/x-www-form-urlencoded",
        ).body
        if (
            not isinstance(body, dict)
            or body.get("token_type", "").lower() != "bearer"
            or body.get("scope") not in ("nova:read", "nova:read nova:write")
            or type(body.get("expires_in")) is not int
            or not 0 < body["expires_in"] <= 300
            or any(
                not isinstance(body.get(key), str) or not 1 <= len(body[key]) <= 16384
                for key in ("access_token", "refresh_token")
            )
            or body["refresh_token"] == previous
        ):
            raise ValueError()
    except Exception:  # noqa: BLE001 - OAuth/store errors must not expose credentials
        raise AuthError("Delegated sign-in failed. Run `nova auth login` again.") from None
    client.token_store.set_refresh_token(credential_profile(client.profile), body["refresh_token"])
    client.access_token = body["access_token"]
    client.access_token_expires_at = time.monotonic() + body["expires_in"]
    return body


def refresh(client):
    with profile_lock(client.profile.name):
        client.access_token = None
        client.access_token_expires_at = None
        token = _read(client)
        if not token:
            raise AuthError("No delegated credential is stored. Run `nova auth login`.")
        _delete(
            client
        )  # A lost response must not leave an old rotating token available for replay.
        return _token(
            client, {"grant_type": "refresh_token", "refresh_token": token}, previous=token
        )


def logout(client):
    with profile_lock(client.profile.name):
        client.token_store.delete_refresh_token_strict(rating_consent_profile(client))
        token = _read(client)
        _delete(client)
        client.access_token = None
        client.access_token_expires_at = None


        if not token:
            return False
        try:
            response = client._send("POST", "/oauth/revoke", raw_body=urlencode({
                "token": token, "token_type_hint": "refresh_token", "client_id": CLIENT_ID,
                "resource": issuer(client.profile) + "/api",
            }).encode(), raw_content_type="application/x-www-form-urlencoded")
            return response.status == 200
        except Exception:  # noqa: BLE001 - transport errors may contain credentials
            return False


def status(client):
    with profile_lock(client.profile.name):
        return {"credential_stored": bool(_read(client)), "server_verified": False}



WRITE_OPERATIONS = set(WRITE_ROUTES.values()) | set(RATING_GRANTS.values())

OPERATIONS = (set(READ_ROUTES.values()) | set(READ_POST_ROUTES.values()) | WRITE_OPERATIONS) - {None}
DEFAULT_OPERATIONS = "vehicles.list_full.v1 vehicles.get_full.v1"


def browser_code(origin, timeout=180, operations=None, scope="nova:read", manual=False):
    operations = DEFAULT_OPERATIONS if operations is None else operations
    if operations is not None and (
        not operations.split() or not set(operations.split()) <= OPERATIONS
    ):
        raise UsageError("Unknown operation. Run nova capabilities --json.")
    if scope not in ("nova:read", "nova:read nova:write"):
        raise UsageError("Use nova:read or nova:read nova:write.")
    if set(operations.split()) & WRITE_OPERATIONS and scope != "nova:read nova:write":
        raise UsageError("Write operations require --scope 'nova:read nova:write'.")
    verifier, state = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    outcome = {}
    done = threading.Event()
    outcome_lock = threading.Lock()
    slots = threading.BoundedSemaphore(32)
    deadline = time.monotonic() + timeout

    class Server(ThreadingMixIn, HTTPServer):
        daemon_threads = True  # An unfinished client must not delay exit.

        def process_request(self, request, client_address):
            if not slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except BaseException:
                slots.release()
                raise

        def process_request_thread(self, request, client_address):
            expiry = threading.Timer(5, self.expire, (request,))
            expiry.daemon = True
            expiry.start()
            try:
                super().process_request_thread(request, client_address)
            finally:
                expiry.cancel()
                slots.release()

        @staticmethod
        def expire(connection):
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        def handle_error(self, request, client_address):
            pass  # Never log callback requests, including interrupted response writes.

        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(max(0.01, min(2, deadline - time.monotonic())))
            return connection, address

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Authorization codes must never enter HTTP request logs.

        def do_POST(self):
            self.send_error(405)

        def do_GET(self):
            parsed = urlsplit(self.path)
            try:
                pairs = parse_qsl(parsed.query, strict_parsing=True, max_num_fields=5)
                fields = dict(pairs)
                if (
                    parsed.path != "/oauth/callback"
                    or parsed.scheme
                    or parsed.netloc
                    or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                    or len(fields) != len(pairs)
                    or set(fields) not in ({"state", "iss", "code"}, {"state", "iss", "error"})
                    or not secrets.compare_digest(fields.get("state", ""), state)
                    or fields.get("iss") != origin
                    or not 1 <= len(fields.get("code", fields.get("error", ""))) <= 2048
                ):
                    raise ValueError()
            except (ValueError, TypeError):
                self.send_error(400)
                return
            with outcome_lock:
                if outcome:
                    self.send_error(400)
                    return
                outcome.update(fields)
            try:
                self.respond()
            finally:
                done.set()

        def respond(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"You can close this window. / Puede cerrar esta ventana.")

    def authorization_url(redirect_uri):
        return (
            origin
            + "/api/oauth/authorize?"
            + urlencode(
                {
                    **({"operations": operations} if operations is not None else {}),
                    "response_type": "code",
                    "client_id": CLIENT_ID,
                    "resource": origin + "/api",
                    "scope": scope,
                    "state": state,
                    "redirect_uri": redirect_uri,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                }
            )
        )

    if manual:
        redirect_uri = "http://127.0.0.1/oauth/callback"
        print("Open this URL in your browser.", file=sys.stderr)
        print(authorization_url(redirect_uri), file=sys.stderr)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                returned = getpass.getpass(
                    'Paste the final callback URL. '
                )
            parsed = urlsplit(returned)
            pairs = parse_qsl(parsed.query, strict_parsing=True, max_num_fields=5)
            fields = dict(pairs)
            if (len(returned) > 8192 or returned.split("?", 1)[0] != redirect_uri
                    or parsed.fragment or len(fields) != len(pairs)
                    or set(fields) != {"state", "iss", "code"}
                    or not secrets.compare_digest(fields.get("state", ""), state)
                    or fields.get("iss") != origin or not 1 <= len(fields.get("code", "")) <= 2048):
                raise ValueError()
        except (ValueError, TypeError, EOFError, getpass.GetPassWarning):
            raise AuthError("Sign-in was not completed.") from None
        return fields["code"], verifier, redirect_uri

    try:
        listener = Server(("127.0.0.1", 0), Callback)
    except OSError:
        raise AuthError(
            "Cannot open a local callback. Run nova auth login --manual."
        ) from None
    with listener as server:
        redirect_uri = f"http://127.0.0.1:{server.server_port}/oauth/callback"
        url = authorization_url(redirect_uri)
        try:
            opened = webbrowser.open(url)
        except Exception:  # noqa: BLE001 - launcher errors may contain the authorization URL
            opened = False
        if not opened:
            raise AuthError("Cannot open the browser. Run nova auth login --manual.")
        while not done.is_set() and time.monotonic() < deadline:
            server.timeout = max(0.01, min(0.1, deadline - time.monotonic()))
            server.handle_request()
    if "code" not in outcome:
        raise AuthError("Browser sign-in was not completed. Run `nova auth login` again.")
    return outcome["code"], verifier, redirect_uri


def rating_consent_profile(client):
    return replace(credential_profile(client.profile), name=credential_profile(client.profile).name + "#rating-consent")


def correction_consented(client):
    # Local discovery hint from completed consent; the API checks live grants on every write.
    read = getattr(getattr(client, 'token_store', None), 'get_refresh_token', None)
    if read is None:
        return False
    try:
        if not _read(client):
            return False
        value = read(rating_consent_profile(client)) or ''
    except Exception:  # noqa: BLE001 - fail closed for discovery if the keyring is locked.
        return False
    return RATING_GRANTS['request_work_order_correction'] in value.split()


def login(client, operations=None, scope="nova:read", manual=False):
    if scope not in ("nova:read", "nova:read nova:write"):
        raise AuthError("Use nova:read or nova:read nova:write.")
    _read(client)  # Fail before opening the browser when the configured keyring is unavailable.
    code, verifier, redirect_uri = (
        browser_code(
            issuer(client.profile),
            operations=operations,
            **({"manual": True} if manual else {}),
            **({"scope": scope} if scope != "nova:read" else {}),
        )
        if operations is not None or scope != "nova:read" or manual
        else browser_code(issuer(client.profile))
    )
    with profile_lock(client.profile.name):
        client.token_store.set_refresh_token(rating_consent_profile(client), '')
        token = _token(
            client,
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
            },
        )
        client.token_store.set_refresh_token(
            rating_consent_profile(client),
            (operations or DEFAULT_OPERATIONS) if token['scope'] == 'nova:read nova:write' else '',
        )
    return {"scope": token["scope"], "resource": issuer(client.profile) + "/api"}
