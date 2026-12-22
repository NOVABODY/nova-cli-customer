"""Action reads and replay; receiver approval remains in Nova web settings."""
from typing import Annotated, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_serializer

from nova_cli_public import legacy_reads
from nova_cli_public.defect_reviews import positive_reference
from nova_cli_public.errors import ApiError

Kind = Literal['cmr.quote_decision', 'defect', 'driver_report', 'repair', 'van']


class Empty(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Actions(Empty):
    after: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=100)] = 100


class Events(Empty):
    after: Annotated[str, Field(min_length=1, max_length=512)] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 100
    kinds: Annotated[list[Kind], Field(min_length=1, max_length=5)] | None = None

    @field_serializer('kinds')
    def join_kinds(self, value):
        return ','.join(dict.fromkeys(value)) if value else None


class ActionKey(Empty):
    action_key: Annotated[str, Field(pattern=r'^cmr-line-[1-9][0-9]{0,9}$'), AfterValidator(positive_reference)]


class Action(BaseModel):
    model_config = ConfigDict(strict=True)
    action_key: str
    kind: Literal['cmr.quote_decision']
    state: Literal['pending', 'not_pending']
    resource: dict | None = None
    can_complete: bool | None = None


class Page(BaseModel):
    model_config = ConfigDict(strict=True)
    items: list[Action]
    has_more: bool
    next_after: int | None


class EventPage(BaseModel):
    model_config = ConfigDict(strict=True)
    items: list[dict]
    next_cursor: str
    has_more: bool


class Webhooks(BaseModel):
    model_config = ConfigDict(strict=True)
    items: list[dict]


MODELS = {'list_actions': Actions, 'get_action': ActionKey, 'list_action_events': Events, 'list_action_webhooks': Empty}
OUTPUTS = {'list_actions': Page, 'get_action': Action, 'list_action_events': EventPage, 'list_action_webhooks': Webhooks}
PATHS = {'list_actions': '/actions', 'list_action_events': '/action-events', 'list_action_webhooks': '/action-webhooks'}


def execute(client, name, arguments):
    query = MODELS[name].model_validate(arguments)
    path = '/actions/' + query.action_key if name == 'get_action' else PATHS[name]
    value = client.request('GET', path, query=query.model_dump(exclude={'action_key'}, exclude_none=True))
    try:
        result = OUTPUTS[name].model_validate(value)
        if name == 'get_action' and result.action_key != query.action_key:
            raise ValueError()
    except ValueError:
        raise ApiError('Invalid action response. / Respuesta de acción no válida.') from None
    return value


def run(args):
    name = args.action_tool
    return execute(legacy_reads.client_from_args(args), name,
        {field: getattr(args, field) for field in MODELS[name].model_fields if getattr(args, field, None) is not None})


CHANGES = (
    'Ask what changed since a saved place. Set kinds to defect, driver_report, repair, van or '
    'cmr.quote_decision (the default). First call without after, save next_cursor, then read the current '
    'lists once. Later, send the saved cursor with the same kinds and read only the records it names. For '
    'reconcile_required, read that kind\'s list again. Events do not authorize a change.')
COMMANDS = []
for command, tool, operation, arguments, description in [
    ('actions list', 'list_actions', 'actions.list.v1', [(['--after'], {'type': 'int', 'default': 0}), (['--limit'], {'type': 'int', 'default': 100})],
     'Read CMR quote actions.'),
    ('actions get', 'get_action', 'actions.get.v1', [(['action_key'], {})],
     'Read current action state.'),
    ('actions events', 'list_action_events', 'action_events.list.v1', [(['--after'], {}), (['--limit'], {'type': 'int', 'default': 100}),
        (['--kinds'], {'nargs': '+', 'choices': get_args(Kind)})],
     CHANGES),
    ('actions webhooks', 'list_action_webhooks', 'action_webhooks.list.v1', [],
     'Read webhook delivery status. Approve receivers in Nova web settings.'),
]:
    COMMANDS.append({'command': command, 'tool': tool, 'grant': operation, 'description': description,
        'arguments': arguments, 'groups': [], 'handler': run, 'defaults': {'action_tool': tool}})
