import json
import os

import pytest

from nova_cli_public import local_files
from nova_cli_public.config import ConfigStore
from nova_cli_public.errors import UsageError
from nova_cli_public.legacy_reads import write_json_file


@pytest.fixture
def umask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@pytest.mark.parametrize('link', [True, False])
def test_json_write_ignores_a_planted_fixed_name(tmp_path, link):
    destination = tmp_path / 'records.json'
    planted = tmp_path / 'records.json.tmp'
    other = tmp_path / 'other.txt'
    other.write_text('unchanged')
    if link:
        planted.symlink_to(other)
    else:
        planted.write_text('unchanged')
    with planted.open() as reader:
        write_json_file(destination, {'id': 'FD-1'})
        assert reader.read() == 'unchanged'
    assert other.read_text() == 'unchanged'
    assert not destination.is_symlink()
    assert json.loads(destination.read_text()) == {'id': 'FD-1'}


def test_profile_write_ignores_a_planted_fixed_name(tmp_path):
    other = tmp_path / 'other.txt'
    other.write_text('unchanged')
    (tmp_path / 'config.tmp').symlink_to(other)
    store = ConfigStore(tmp_path / 'config.json')
    store.set_profile('personal')
    assert other.read_text() == 'unchanged'
    assert not store.path.is_symlink()
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_export_keeps_the_mode_that_the_umask_selects(tmp_path, umask):
    destination = tmp_path / 'records.json'
    write_json_file(destination, {})
    assert destination.stat().st_mode & 0o777 == 0o644


def test_existing_temporary_name_is_refused(tmp_path, monkeypatch):
    other = tmp_path / 'other.txt'
    other.write_text('unchanged')
    monkeypatch.setattr(local_files.secrets, 'token_hex', lambda size: 'known')
    (tmp_path / '.nova-known.tmp').symlink_to(other)
    with pytest.raises(UsageError):
        write_json_file(tmp_path / 'records.json', {})
    assert other.read_text() == 'unchanged'


def test_failed_replace_leaves_no_temporary_file(tmp_path):
    destination = tmp_path / 'records.json'
    destination.mkdir()
    with pytest.raises(UsageError):
        write_json_file(destination, {})
    assert [path.name for path in tmp_path.iterdir()] == ['records.json']
