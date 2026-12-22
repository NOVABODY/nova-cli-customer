import asyncio
from pathlib import Path

import pytest
from mcp import types

from nova_cli_public.mcp import create_server


class FileReader:
    def __init__(self):
        self.calls = []

    def tool_schemas(self):
        return {"review_cortex_file": {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]}}

    def output_schema(self, name):
        return {"type": "object"}

    def run(self, name, arguments):
        self.calls.append(name)
        return {'content': Path(arguments['file']).read_text()}


def call(server, path):
    result = asyncio.run(server.request_handlers[types.CallToolRequest](types.CallToolRequest(
        method='tools/call', params=types.CallToolRequestParams(name='review_cortex_file',
        arguments={'file': str(path)}))))
    return result.root


def test_unconfigured_mcp_cannot_read_local_files(tmp_path):
    source = tmp_path / 'private.csv'
    source.write_text('private')
    service = FileReader()
    result = call(create_server(service), source)
    assert result.isError, 'Local reads need a folder selected outside model arguments'
    assert not service.calls


def test_selected_folder_allows_a_snapshot_of_the_file(tmp_path):
    source = tmp_path / 'fleet.csv'
    source.write_text('allowed')
    service = FileReader()
    result = call(create_server(service, file_root=tmp_path), source)
    assert not result.isError, result
    assert result.structuredContent == {'content': 'allowed'}
    assert service.calls == ['review_cortex_file']



@pytest.mark.parametrize('kind', ['absolute', 'traversal', 'file_link', 'directory_link', 'directory'])
def test_mcp_cannot_read_outside_selected_folder_or_follow_links(tmp_path, kind):
    root = tmp_path / 'allowed'
    root.mkdir()
    private = tmp_path / 'private.csv'
    private.write_text('private')
    if kind == 'absolute':
        selected = private
    elif kind == 'traversal':
        selected = root / '..' / private.name
    elif kind == 'file_link':
        selected = root / 'link.csv'
        selected.symlink_to(private)
    elif kind == 'directory_link':
        (root / 'outside').symlink_to(tmp_path, target_is_directory=True)
        selected = root / 'outside' / private.name
    else:
        selected = root
    service = FileReader()
    result = call(create_server(service, file_root=root), selected)
    assert result.isError and not service.calls
    assert 'private' not in str(result)


def test_original_file_swap_cannot_change_the_bytes_a_tool_receives(tmp_path):
    source = tmp_path / 'fleet.csv'
    source.write_text('allowed')
    service = FileReader()
    run = service.run

    def swap(name, arguments):
        source.write_text('private')
        return run(name, arguments)

    service.run = swap
    result = call(create_server(service, file_root=tmp_path), source)
    assert result.structuredContent == {'content': 'allowed'}
    assert source.read_text() == 'private'


def test_relative_input_is_resolved_within_selected_folder(tmp_path):
    (tmp_path / 'fleet.csv').write_text('allowed')
    result = call(create_server(FileReader(), file_root=tmp_path), 'fleet.csv')
    assert not result.isError and result.structuredContent == {'content': 'allowed'}


@pytest.mark.parametrize('name,value', [('photo_file', ['photo.png']),
    ('odometer_photo_path', 'photo.png'), ('work_photo_path', 'photo.png')])
def test_workflow_photo_inputs_require_selected_folder_and_snapshot_bytes(tmp_path, name, value):
    from nova_cli_public.errors import UsageError
    from nova_cli_public.local_inputs import local_inputs
    raw = b'\x89PNG\r\n\x1a\nsynthetic'
    (tmp_path / 'photo.png').write_bytes(raw)
    with pytest.raises(UsageError), local_inputs({name: value}, None):
        pytest.fail('Unselected file was admitted')
    with local_inputs({name: value}, tmp_path) as values:
        path = values[name][0] if isinstance(value, list) else values[name]
        (tmp_path / 'photo.png').write_bytes(b'changed')
        assert Path(path).read_bytes() == raw


def test_completion_storage_key_needs_no_file_root():
    from nova_cli_public.local_inputs import local_inputs
    values = {'work_photo_path': 'photos/work_orders/2/date/photo.png'}
    with local_inputs(values, None) as prepared:
        assert prepared == values


def test_custody_file_limit_is_checked_before_any_file_read(tmp_path, monkeypatch):
    from nova_cli_public import local_inputs
    from nova_cli_public.errors import UsageError
    monkeypatch.setattr(local_inputs, '_read', lambda *a: pytest.fail('Do not read an oversized list'))
    with pytest.raises(UsageError), local_inputs.local_inputs({'photo_file': ['photo.png'] * 13}, tmp_path):
        pytest.fail('Oversized list was admitted')


@pytest.mark.parametrize('name,arguments', [
    ('list_vehicles', {'extra_file': ['notes.txt', 'notes.txt']}),
    ('list_vehicles', {'file': 'notes.txt'}),
    ('unknown_tool', {'file': 'notes.txt'}),
    ('create_vehicle_report', {'data_file': ['notes.txt', 'notes.txt']}),
])
def test_mcp_refuses_unsupported_file_arguments_before_reading(tmp_path, monkeypatch, name, arguments):
    from nova_cli_public import local_inputs

    (tmp_path / 'notes.txt').write_text('{}')
    monkeypatch.setattr(local_inputs, '_read', lambda *args: pytest.fail('Read a file before validation'))
    service = FileReader()
    server = create_server(service, file_root=tmp_path)
    result = asyncio.run(server.request_handlers[types.CallToolRequest](types.CallToolRequest(
        method='tools/call', params=types.CallToolRequestParams(name=name, arguments=arguments)))).root
    assert result.isError and result.structuredContent == {'error': {'code': 'invalid_arguments'}}
    assert not service.calls


def test_mcp_still_accepts_a_list_of_custody_photos(tmp_path):
    from nova_cli_public.local_inputs import local_inputs
    from nova_cli_public.reads import MODELS

    for index in range(12):
        (tmp_path / f'{index}.png').write_bytes(b'\x89PNG\r\n\x1a\npayload')
    names = [f'{index}.png' for index in range(12)]
    fields = MODELS['check_in_vehicle'].model_fields
    with local_inputs({'photo_file': names}, tmp_path, tool='check_in_vehicle', fields=fields) as values:
        assert [Path(path).name for path in values['photo_file']] == names
