"""Rental vans: due-back date, return, list filters and the return scan."""
import asyncio
import io
import json
from email.message import Message
from urllib.parse import parse_qs, urlsplit

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from nova_cli_public import cli, legacy_reads
from nova_cli_public.client import ApiClient
from nova_cli_public.config import Profile
from nova_cli_public.errors import ApiError
from nova_cli_public.mcp import create_server
from nova_cli_public.reads import CustomerReadService

BACK = {'id': 'VAN-7', 'rental_returned_on': None, 'is_active': True}
RETURNED = {'id': 'VAN-7', 'rental_returned_on': '2026-12-31', 'is_active': False}
AT = '2027-01-02T15:00:00Z'
VAN = {'fleet_id': 'R7', 'vin': '1HGCM82633A004352', 'plate': 'R7', 'year': 2021, 'make': 'Ford', 'model': 'Transit',
       'ownership': 'rental', 'rental_id': 'RA-1', 'rental_due_back': '2027-01-15'}

class Opener:
    def __init__(self, value): self.value, self.calls = value, []

    def open(self, request, timeout=None):
        self.calls.append(request)
        result = io.BytesIO(json.dumps(self.value).encode())
        result.status, result.headers = 200, Message()
        result.headers['Content-Type'] = 'application/json'
        return result


def client(value):
    api = ApiClient(Profile('test', 'https://nova.example/api'), object(), opener=Opener(value))
    api.access_token = 'synthetic-access'
    return api


def run_cli(monkeypatch, api, words):
    monkeypatch.setattr(legacy_reads, 'client_from_args', lambda args: api)
    args = cli.build_parser().parse_args(words)
    return args.handler(args)


def call_tool(api, name, arguments):
    async def call():
        async with create_connected_server_and_client_session(create_server(CustomerReadService(api))) as sdk:
            return await sdk.call_tool(name, arguments)
    return asyncio.run(call())



@pytest.mark.parametrize('words,name,arguments,value,method,path,body', [
    (['vehicle', 'return', 'VAN-7', '--returned-on', '2026-12-31'], 'return_rental_vehicle',
     {'vehicle_id': 'VAN-7', 'returned_on': '2026-12-31'}, RETURNED, 'PATCH', '/vehicles/VAN-7',
     {'rental_returned_on': '2026-12-31'}),
    (['vehicle', 'return', 'VAN-7', '--undo'], 'return_rental_vehicle', {'vehicle_id': 'VAN-7', 'undo': True}, BACK,
     'PATCH', '/vehicles/VAN-7', {'rental_returned_on': None}),
    (['vehicle', 'return', 'VAN-7', '--returned-on', '2026-12-31', '--expected-rental-started-at', '2026-12-01T10:00:00Z'],
     'return_rental_vehicle', {'vehicle_id': 'VAN-7', 'returned_on': '2026-12-31',
     'expected_rental_started_at': '2026-12-01T10:00:00Z'}, RETURNED, 'PATCH', '/vehicles/VAN-7',
     {'rental_returned_on': '2026-12-31', 'expected_rental_started_at': '2026-12-01T10:00:00Z'}),
    (['vehicle', 'update', 'VAN-7', '--data', '{"rental_due_back":"2027-01-15"}'], 'update_vehicle',
     {'vehicle_id': 'VAN-7', 'data': {'rental_due_back': '2027-01-15'}}, BACK, 'PATCH', '/vehicles/VAN-7',
     {'rental_due_back': '2027-01-15'}),
    (['vehicle', 'create', '--data', json.dumps(VAN)], 'create_vehicle', {'data': VAN}, BACK, 'POST', '/vehicles', VAN),
    (['pave-scan', 'request', 'VAN-7', '--inspection-type', 'rental_return', '--preferred-at', AT],
     'request_vehicle_pave_scan', {'vehicle_id': 'VAN-7', 'inspection_type': 'rental_return', 'preferred_at': AT},
     {'id': 7, 'state': 'requested', 'preferred_at': AT}, 'POST', '/vehicles/VAN-7/pave-scan-requests',
     {'inspection_type': 'rental_return', 'preferred_at': AT}),
])
def test_command_and_tool_send_the_same_change(monkeypatch, words, name, arguments, value, method, path, body):
    api = client(value)
    assert run_cli(monkeypatch, api, words) == value
    result = call_tool(api, name, arguments)
    assert not result.isError and result.structuredContent == value
    assert len(api.opener.calls) == 2
    for request in api.opener.calls:
        assert request.get_method() == method and request.full_url == 'https://nova.example/api' + path
        assert json.loads(request.data) == body


@pytest.mark.parametrize('value', [BACK, RETURNED | {'is_active': True}, RETURNED | {'id': 'VAN-8'}])
def test_a_return_is_not_claimed_when_the_van_does_not_show_it(monkeypatch, value):
    api = client(value)
    with pytest.raises(ApiError) as error:
        run_cli(monkeypatch, api, ['vehicle', 'return', 'VAN-7', '--returned-on', '2026-12-31'])
    assert error.value.code == 'outcome_unknown'
    assert call_tool(api, 'return_rental_vehicle', {'vehicle_id': 'VAN-7', 'returned_on': '2026-12-31'}).isError


@pytest.mark.parametrize('arguments', [{}, {'undo': True, 'returned_on': '2026-12-31'}, {'returned_on': 'soon'}])
def test_a_return_needs_one_date_or_an_undo(arguments):
    api = client(RETURNED)
    assert call_tool(api, 'return_rental_vehicle', {'vehicle_id': 'VAN-7', **arguments}).isError
    assert not api.opener.calls


def test_a_scan_request_reports_a_preferred_time_that_was_not_saved(monkeypatch):
    api = client({'id': 7, 'state': 'requested', 'preferred_at': None})
    with pytest.raises(ApiError) as error:
        run_cli(monkeypatch, api, ['pave-scan', 'request', 'VAN-7', '--preferred-at', AT])
    assert error.value.code == 'outcome_unknown'


def test_rental_filters_reach_the_api(monkeypatch):
    page = {'items': [{'id': 'VAN-7', 'ownership': 'rental', 'rental_due_back': '2027-01-01'}], 'total': 1}
    api = client(page)
    assert run_cli(monkeypatch, api, ['vehicle', 'list', '--ownership', 'rental', '--rental-due-by', '2027-01-02']) == page
    result = call_tool(api, 'list_vehicles', {'ownership': 'rental', 'rental_due_by': '2027-01-02'})
    assert not result.isError and result.structuredContent == page
    for request in api.opener.calls:
        query = parse_qs(urlsplit(request.full_url).query)
        assert query['ownership'] == ['rental'] and query['rental_due_by'] == ['2027-01-02']


@pytest.mark.parametrize('item', [
    {'ownership': 'dsp_owned'}, {'ownership': 'rental'}, {'ownership': 'rental', 'rental_due_back': '2027-01-03'}])
def test_an_unfiltered_list_from_an_older_api_is_refused(monkeypatch, item):
    api = client({'items': [item], 'total': 1})
    with pytest.raises(ApiError) as error:
        run_cli(monkeypatch, api, ['vehicle', 'list', '--ownership', 'rental', '--rental-due-by', '2027-01-02'])
    assert error.value.code == 'not_available_yet'
