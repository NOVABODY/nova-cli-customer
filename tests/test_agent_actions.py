"""CLI and local MCP action adapters use the actual transport signature."""
import asyncio
import inspect

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from nova_cli_public import cli, legacy_reads
from nova_cli_public.client import ApiClient
from nova_cli_public.mcp import create_server
from nova_cli_public.read_routes import admitted_read
from nova_cli_public.reads import CustomerReadService

CASES = [
    (['list'], 'list_actions', {}, '/actions', {'after': 0, 'limit': 100}, {'items': [], 'has_more': False, 'next_after': None}),
    (['get', 'cmr-line-9'], 'get_action', {'action_key': 'cmr-line-9'}, '/actions/cmr-line-9', {},
     {'action_key': 'cmr-line-9', 'kind': 'cmr.quote_decision', 'state': 'not_pending'}),
    (['events', '--after', 'opaque'], 'list_action_events', {'after': 'opaque'}, '/action-events', {'after': 'opaque', 'limit': 100},
     {'items': [], 'next_cursor': 'next', 'has_more': False}),
    (['events', '--kinds', 'defect', 'repair'], 'list_action_events', {'kinds': ['defect', 'repair']}, '/action-events',
     {'limit': 100, 'kinds': 'defect,repair'},
     {'items': [{'event_id': 'ae-1-2', 'type': 'record.changed', 'kind': 'repair', 'change': 'finished',
                 'resource': {'type': 'defect', 'id': 'FD-012'}, 'vehicle_id': 'VAN-0007'}], 'next_cursor': 'next', 'has_more': False}),
    (['webhooks'], 'list_action_webhooks', {}, '/action-webhooks', {}, {'items': []}),
]


@pytest.mark.parametrize('argv,tool,arguments,path,query,result', CASES)
def test_cli_and_stdio_mcp_share_scoped_action_contract(monkeypatch, argv, tool, arguments, path, query, result):
    calls = []
    class Api:
        def request(self, method, target, **kwargs):
            inspect.signature(ApiClient.request).bind(self, method, target, **kwargs)
            calls.append((method, target, kwargs))
            return result
    api = Api()
    monkeypatch.setattr(legacy_reads, 'client_from_args', lambda args: api)
    args = cli.build_parser().parse_args(['actions', *argv])
    assert args.handler(args) == result
    async def run():
        async with create_connected_server_and_client_session(create_server(CustomerReadService(api))) as sdk:
            tools = {tool.name: tool for tool in (await sdk.list_tools()).tools}
            assert tools[tool].annotations.readOnlyHint
            response = await sdk.call_tool(tool, arguments)
            assert not response.isError and response.structuredContent == result
    asyncio.run(run())
    assert calls == [('GET', path, {'query': query})] * 2
    assert admitted_read(path)


def test_lookup_rejects_a_different_action_key():
    from nova_cli_public.errors import ApiError
    class Api:
        def request(self, method, path, **kwargs):
            inspect.signature(ApiClient.request).bind(self, method, path, **kwargs)
            return {'action_key': 'cmr-line-8', 'kind': 'cmr.quote_decision', 'state': 'not_pending'}
    with pytest.raises(ApiError):
        CustomerReadService(Api()).run('get_action', {'action_key': 'cmr-line-9'})


@pytest.mark.parametrize('key', ['cmr-line-0', 'cmr-line-2147483648', 'cmr-line-9999999999999999999'])
def test_invalid_action_keys_never_transport(key):
    from pydantic import ValidationError
    class Api:
        def request(self, *args, **kwargs):
            raise AssertionError('Invalid action key reached transport')
    with pytest.raises(ValidationError):
        CustomerReadService(Api()).run('get_action', {'action_key': key})


def test_unknown_change_kind_never_transports():
    from pydantic import ValidationError
    class Api:
        def request(self, *args, **kwargs):
            raise AssertionError('Unknown kind reached transport')
    with pytest.raises(ValidationError):
        CustomerReadService(Api()).run('list_action_events', {'kinds': ['work_order']})
