"""Action reads and replay; receiver approval remains in Nova web settings."""
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from nova_cli_public import legacy_reads
from nova_cli_public.defect_reviews import positive_reference
from nova_cli_public.errors import ApiError


class Empty(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Actions(Empty):
    after: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=100)] = 100


class Events(Empty):
    after: Annotated[str, Field(min_length=1, max_length=512)] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 100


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


COMMANDS = []
for command, tool, operation, arguments, description in [
    ('actions list', 'list_actions', 'actions.list.v1', [(['--after'], {'type': 'int', 'default': 0}), (['--limit'], {'type': 'int', 'default': 100})],
     'Read CMR quote actions. / Consulta las acciones de cotizaciones de CMR.'),
    ('actions get', 'get_action', 'actions.get.v1', [(['action_key'], {})],
     'Read current action state. / Consulta el estado actual de una acción.'),
    ('actions events', 'list_action_events', 'action_events.list.v1', [(['--after'], {}), (['--limit'], {'type': 'int', 'default': 100})],
     'Read action changes. Capture the head before a snapshot. / Consulta los cambios de acciones. Guarda el cursor antes de crear una instantánea.'),
    ('actions webhooks', 'list_action_webhooks', 'action_webhooks.list.v1', [],
     'Read webhook delivery status. Approve receivers in Nova web settings. / Consulta el estado de envío. Autoriza los receptores en los ajustes web de Nova.'),
]:
    COMMANDS.append({'command': command, 'tool': tool, 'grant': operation, 'description': description,
        'arguments': arguments, 'groups': [], 'handler': run, 'defaults': {'action_tool': tool}})
