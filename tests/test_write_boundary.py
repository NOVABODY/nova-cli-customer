import io
import json
import urllib.error
from email.message import Message
from http.client import IncompleteRead

import pytest

from nova_cli_public.client import ApiClient
from nova_cli_public.config import Profile
from nova_cli_public.errors import ApiError


class Opener:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def open(self, request, timeout):
        self.calls.append(request)
        if self.error:
            raise self.error
        response = io.BytesIO(b'{"ok":true}')
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = "application/json"
        return response


@pytest.mark.parametrize("status", [401, 409, 422, 302, 500, 503])
def test_write_http_error_is_sent_once_without_refresh_retry(status, monkeypatch):
    headers = Message()
    headers["Content-Type"] = "application/json"
    body = {"detail": {"code": "state_changed", "expected_version": 3}}
    error = urllib.error.HTTPError(
        "https://nova.example/api/work-orders/WO-1/complete",
        status,
        "error",
        headers,
        io.BytesIO(json.dumps(body).encode()),
    )
    opener = Opener(error)
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    client.access_token = "synthetic-access"
    monkeypatch.setattr(client, "refresh", lambda: pytest.fail("Mutation was retried via refresh"))
    with pytest.raises(ApiError) as raised:
        client.request("POST", "/work-orders/WO-1/complete", json_body={"last_mileage": 100})
    assert raised.value.status == status
    if status >= 500 or 300 <= status < 400:
        assert raised.value.code == "outcome_unknown"
        assert raised.value.detail is None
    else:
        assert raised.value.detail == body["detail"]
    assert len(opener.calls) == 1


def test_write_timeout_has_unknown_outcome_and_is_not_retried():
    opener = Opener(TimeoutError("synthetic timeout"))
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    client.access_token = "synthetic-access"
    with pytest.raises(ApiError) as raised:
        client.request("POST", "/vehicles/VAN-1/notes", json_body={"body": "Note"})
    assert raised.value.code == "outcome_unknown"
    assert len(opener.calls) == 1


def test_write_can_refresh_once_before_first_send(monkeypatch):
    opener = Opener()
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    refreshed = []

    def refresh():
        refreshed.append(True)
        client.access_token = "synthetic-access"

    monkeypatch.setattr(client, "refresh", refresh)
    assert client.request("POST", "/vehicles/VAN-1/notes", json_body={"body": "Note"}) == {
        "ok": True
    }
    assert refreshed == [True]
    assert len(opener.calls) == 1


def test_signed_upload_has_no_bearer_credentials(monkeypatch):
    monkeypatch.setenv('NOVA_UPLOAD_ORIGINS', 'https://storage.example')
    opener = Opener()
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    client.access_token = "synthetic-access"
    client.put_bytes(
        "https://storage.example/photo?signature=synthetic", b"photo", content_type="image/png"
    )
    request = opener.calls[0]
    assert request.method == "PUT"
    assert request.data == b"photo"
    assert not any(key.lower() == "authorization" for key in request.headers)


@pytest.mark.parametrize(
    "url", ["http://storage.example/photo", "https://user:pass@storage.example/photo"]
)
def test_signed_upload_rejects_unsafe_url_without_sending(url):
    from nova_cli_public.errors import UsageError

    opener = Opener()
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    with pytest.raises(UsageError):
        client.put_bytes(url, b"photo", content_type="image/png")
    assert opener.calls == []


def test_signed_upload_redirect_is_not_followed(monkeypatch):
    monkeypatch.setenv('NOVA_UPLOAD_ORIGINS', 'https://storage.example')
    headers = Message()
    headers["Location"] = "https://other.example/photo"
    error = urllib.error.HTTPError(
        "https://storage.example/photo", 307, "redirect", headers, io.BytesIO()
    )
    opener = Opener(error)
    client = ApiClient(Profile("test", "https://nova.example/api"), object(), opener=opener)
    with pytest.raises(ApiError) as raised:
        client.put_bytes("https://storage.example/photo", b"photo", content_type="image/png")
    assert raised.value.status == 307
    assert len(opener.calls) == 1


def test_expired_write_token_refreshes_before_the_only_mutation_send(monkeypatch):
    import time

    opener = Opener()
    client = ApiClient(Profile('test', 'https://nova.example/api'), object(), opener=opener)
    client.access_token = 'old-access'
    client.access_token_expires_at = 99
    monkeypatch.setattr(time, 'monotonic', lambda: 100)
    refreshed = []

    def refresh():
        refreshed.append(True)
        client.access_token = 'new-access'
        client.access_token_expires_at = 400

    monkeypatch.setattr(client, 'refresh', refresh)
    client.request('POST', '/vehicles/VAN-1/notes', json_body={'body': 'Synthetic note'})
    assert refreshed == [True], 'Refresh a known expired token before sending a write'
    assert len(opener.calls) == 1
    assert opener.calls[0].get_header('Authorization') == 'Bearer new-access'


UNREADABLE = [b'\xff\xfe', b'{"count":' + b'9' * 5000 + b'}', b'[' * 200_000]


def write(error=None, body=b'{}', **changes):
    class Reply(io.BytesIO):
        status = 200
        headers = Message()

        def read(self, size=-1):
            if 'failure' in changes:
                raise changes['failure']
            return super().read(size)

    class Once(Opener):
        def open(self, request, timeout):
            self.calls.append(request)
            if error is not None:
                raise urllib.error.HTTPError(request.full_url, error, 'error', Message(), Reply(body))
            return Reply(body)

    opener = Once()
    client = ApiClient(Profile('test', 'https://nova.example/api'), object(), opener=opener)
    client.access_token = 'synthetic-access'
    with pytest.raises(ApiError) as raised:
        client.request('POST', '/vehicles/VAN-1/notes', json_body={'body': 'Note'})
    assert len(opener.calls) == 1
    return raised.value


@pytest.mark.parametrize('body', UNREADABLE)
@pytest.mark.parametrize('status', [None, 502])
def test_unreadable_write_response_has_unknown_outcome(status, body):
    error = write(status, body)
    assert error.code == 'outcome_unknown' and error.status == status


@pytest.mark.parametrize('body', UNREADABLE)
def test_unreadable_refusal_keeps_its_status(body):
    error = write(409, body)
    assert error.status == 409 and error.code is None and error.detail is None


@pytest.mark.parametrize('failure', [TimeoutError('slow'), OSError('tls'), IncompleteRead(b'')])
def test_interrupted_write_response_has_unknown_outcome(failure):
    assert write(failure=failure).code == 'outcome_unknown'
    assert write(502, failure=failure).code == 'outcome_unknown'
    assert write(422, failure=failure).status == 422


def test_unreadable_write_response_reaches_mcp_as_unknown():
    import asyncio

    from mcp.shared.memory import create_connected_server_and_client_session

    from nova_cli_public.mcp import create_server
    from nova_cli_public.reads import CustomerReadService

    class Unreadable(Opener):
        def open(self, request, timeout):
            self.calls.append(request)
            raise urllib.error.HTTPError(request.full_url, 502, 'error', Message(), io.BytesIO(b'\xff'))

    client = ApiClient(Profile('test', 'https://nova.example/api'), object(), opener=Unreadable())
    client.access_token = 'synthetic-access'

    async def check():
        async with create_connected_server_and_client_session(create_server(CustomerReadService(client))) as sdk:
            return await sdk.call_tool('add_vehicle_note', {'vehicle_id': 'VAN-1', 'body': 'Note'})

    result = asyncio.run(check())
    assert result.isError and result.structuredContent == {'error': {'code': 'outcome_unknown'}}


class Sized(io.BytesIO):
    status = 200

    def __init__(self, body=b'{}'):
        super().__init__(body)
        self.headers, self.sizes = Message(), []

    def read(self, size=-1):
        assert size >= 0, 'Every response read needs a byte limit'
        self.sizes.append(size)
        return super().read(size)


def limited_client(reply, status=None):
    class Reply(Opener):
        def open(self, request, timeout):
            self.calls.append(request)
            if status is not None:
                raise urllib.error.HTTPError(request.full_url, status, 'error', reply.headers, reply)
            return reply

    client = ApiClient(Profile('test', 'https://nova.example/api'), object(), opener=Reply())
    client.access_token = 'synthetic-access'
    return client


def test_response_and_error_bodies_are_read_with_a_limit(monkeypatch):
    from nova_cli_public import client as module

    reply = Sized()
    assert limited_client(reply).request('GET', '/vehicles') == {}
    assert reply.sizes == [module.RESPONSE_MAX_BYTES + 1]
    reply = Sized()
    with pytest.raises(ApiError) as raised:
        limited_client(reply, 404).request('GET', '/vehicles')
    assert raised.value.status == 404 and reply.sizes == [module.ERROR_MAX_BYTES + 1]


def test_oversized_bodies_are_refused_without_losing_the_outcome(monkeypatch):
    from nova_cli_public import client as module

    monkeypatch.setattr(module, 'RESPONSE_MAX_BYTES', 8)
    monkeypatch.setattr(module, 'ERROR_MAX_BYTES', 8)
    large = b'{"detail":"too long"}'
    with pytest.raises(ApiError) as raised:
        limited_client(Sized(large)).request('GET', '/vehicles')
    assert raised.value.code is None
    with pytest.raises(ApiError) as raised:
        limited_client(Sized(large)).request('POST', '/vehicles/VAN-1/notes', json_body={'body': 'Note'})
    assert raised.value.code == 'outcome_unknown'
    with pytest.raises(ApiError) as raised:
        limited_client(Sized(large), 409).request('POST', '/vehicles/VAN-1/notes', json_body={'body': 'Note'})
    assert raised.value.status == 409 and raised.value.detail is None


def test_upload_response_is_read_with_a_limit():
    from nova_cli_public import client as module

    reply = Sized(b'stored')
    limited_client(reply).put_bytes('https://nova.example/photo', b'photo', content_type='image/png')
    assert reply.sizes == [module.ERROR_MAX_BYTES]
