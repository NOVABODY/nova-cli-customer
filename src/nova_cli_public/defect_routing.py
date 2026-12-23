"""Shop selection and request routing use explicit operation consent."""
import json
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from nova_cli_public import legacy_reads
from nova_cli_public.defect_reviews import Approve, DefectId, positive_reference
from nova_cli_public.errors import ApiError
from nova_cli_public.repair_consent import call, require_rush_acknowledgment, without_bundle_fields

Reference = Annotated[str, Field(pattern=r'^(?:RR-)?[0-9]{1,14}$'), AfterValidator(positive_reference)]
VehicleId = Annotated[str, Field(pattern=r'^(?:VAN-)?[0-9]{1,14}$'), AfterValidator(positive_reference)]


class Shops(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    vehicle_id: VehicleId
    defect_id: DefectId | None = None
    include_out_of_scope: bool | None = Field(default=None, description='Also list shops with no relationship with the van\'s fleet company. The DSP pays the full repair cost there.')
    repair_group: Literal["AMR", "PM"] | None = None
    repair_type: Literal['mechanical', 'cnmr', 'pm', 'tires', 'detailing', 'netradyne', 'body']
    service_station_code: str | None = Field(default=None, max_length=20)


class Route(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    rr_id: Reference
    vendor_workshop_id: int = Field(ge=1, le=2147483647)
    mode: Literal['resume', 'reroute'] = 'resume'
    is_rush: bool | None = Field(default=None, description='Ask for rush. Needs --rush-acknowledged.')
    rush_acknowledged: bool | None = Field(default=None, description=Approve.model_fields['rush_acknowledged'].description)
    key_location: str | None = Field(default=None, max_length=80, description='Where the shop can find the keys.')
    accept_out_of_fmc_cost: bool | None = Field(default=None, description=Approve.model_fields['accept_out_of_fmc_cost'].description)
    accept_dsp_responsibility: bool | None = Field(default=None,
        description='Accept that the DSP pays when the shop has no rental-company relationship. Only set after explicit consent.')


MODELS = {'list_defect_routing_shops': Shops, 'route_repair_request': Route}


def run(args):
    name = args.routing_tool
    values = MODELS[name].model_validate({key: getattr(args, key) for key in MODELS[name].model_fields
        if hasattr(args, key)}).model_dump(exclude_none=True)
    require_rush_acknowledgment(values)
    client = legacy_reads.client_from_args(args)
    if name == 'list_defect_routing_shops':
        return client.request('GET', '/vendor-workshops', query=values)
    path = '/repair-requests/' + values.pop('rr_id') + '/route'
    value = call(client, 'POST', path, fields=Route.model_fields, query={'mode': values.pop('mode')}, json_body=values)
    valid = isinstance(value, dict) and isinstance(value.get('work_order_ids'), list)
    try:
        valid = (valid and value['id'].startswith('RR-')
            and int(value['id'][3:]) == int(args.rr_id.split('-')[-1])
            and value.get('status') in ('open', 'accepted', 'cancelled', 'fulfilled', 'stale'))
        json.dumps(value, allow_nan=False)
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        valid = False
    if not valid:
        raise ApiError('The routing outcome is unknown. Read the request before another attempt.', code='outcome_unknown')
    return without_bundle_fields(value)


COMMANDS = [
    {'command': 'defect-routing shops', 'tool': 'list_defect_routing_shops',
     'grant': 'vendor_workshops.list.v1', 'groups': [], 'handler': run,
     'description': 'Read shop eligibility for this van and repair type.',
     'defaults': {'routing_tool': 'list_defect_routing_shops'},
     'arguments': [(['--vehicle-id'], {'required': True}), (['--repair-type'], {'required': True}),
                   (['--repair-group'], {'choices': ['AMR', 'PM'],
                    'help': 'Catalog group for a new defect.'}),
                   (['--service-station-code'], {'default': None}),
                   (['--defect-id'], {'default': None}), (['--include-out-of-scope'], {'action': 'BooleanOptionalAction', 'default': None,
                    'help': Shops.model_fields['include_out_of_scope'].description})]},
    {'command': 'defect-routing resume', 'tool': 'route_repair_request',
     'grant': 'repair_requests.route.v1', 'scope': 'nova:read nova:write', 'effect': 'remote_write',
     'groups': [], 'handler': run, 'defaults': {'routing_tool': 'route_repair_request'},
     'description': 'Route an open repair request to the selected eligible shop.',
     'arguments': [(['rr_id'], {}), (['--vendor-workshop-id'], {'required': True, 'type': 'int'}),
                   (['--mode'], {'default': 'resume'}),
                   (['--rush', '--is-rush'], {'dest': 'is_rush', 'action': 'store_true', 'default': None,
                    'help': Route.model_fields['is_rush'].description}),
                   (['--key-location'], {'help': Route.model_fields['key_location'].description}),
                   *[(['--' + name.replace('_', '-')], {'action': 'store_true', 'default': None,
                       'help': Route.model_fields[name].description})
                     for name in ('rush_acknowledged', 'accept_out_of_fmc_cost', 'accept_dsp_responsibility')]]},
]
