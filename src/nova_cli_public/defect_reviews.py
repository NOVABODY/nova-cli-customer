"""Native review adapters; authorization and routing remain in the API."""
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from nova_cli_public import legacy_reads
from nova_cli_public.errors import ApiError


def positive_reference(value):
    if not 1 <= int(value.rsplit("-", 1)[-1]) <= 2147483647:
        raise ValueError("Use a positive record ID.")
    return value


DefectId = Annotated[str, Field(max_length=100, pattern=r"^(?:FD-)?[0-9]{1,14}$"), AfterValidator(positive_reference)]


class Queue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dsp_id: Annotated[str, Field(max_length=100, pattern=r"^(?:DSP-)?[0-9]{1,14}$"), AfterValidator(positive_reference)] | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class History(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    defect_id: DefectId


class Decision(History):
    reason: str | None = Field(default=None, max_length=500)
    is_rush: bool | None = None
    rush_acknowledged: bool | None = Field(default=None, description='Confirm priority repair before FMC approval and DSP full-cost risk if declined.')
    is_critical: bool | None = None
    key_location: str | None = Field(default=None, max_length=80)
    vendor_workshop_id: int | None = None
    external_vendor_id: int | None = Field(default=None, gt=0)
    additional_defect_ids: list[DefectId] | None = Field(default=None, max_length=100)
    dsp_contact_user_id: int | None = Field(default=None, gt=0)
    override_eligibility: bool | None = None
    accept_dsp_responsibility: bool | None = None
    accept_out_of_fmc_cost: bool | None = Field(default=None, description="Accept the full DSP repair cost for one AMR or PM defect at the selected shop, including bypass of pending or rejected rental approval. Only set after explicit consent.")
    service_station_code: str | None = Field(default=None, max_length=20)
    reject_reason_code: str | None = Field(default=None, max_length=40)


class OutsideRepair(History):
    note: str = Field(min_length=1, max_length=500, description="Who repaired it and how. The shop sees it when --release-repair cancels its repair.")
    release_repair: bool = Field(default=False, description=(
        "Also take only this defect off its own open repair; the shop is told the repair is canceled. "
        "Use only when outside-check shows can_release true and the user agreed."))


ACTIVE_WORK = ("{message} Run nova defect-review outside-check {defect_id}. If can_release is true and the user agrees, "
               "repeat with --release-repair. Otherwise a shared repair, vendor request or body repair needs Nova Fora support.")

MODELS = {
    "list_defect_review_queue": Queue,
    "list_defect_reviews": History,
    "approve_defect_review": Decision,
    "reject_defect_review": Decision,
    "check_external_completion": History,
    "complete_defect_externally": OutsideRepair,
}


def run(args):
    values = MODELS[args.review_tool].model_validate({
        key: getattr(args, key) for key in MODELS[args.review_tool].model_fields
        if hasattr(args, key)
    }).model_dump(exclude_none=True)
    client = legacy_reads.client_from_args(args)
    if args.review_tool == "list_defect_review_queue":
        return client.request("GET", "/defect-reviews/queue", query=values)
    defect_id = values.pop("defect_id")
    path = "/defect-reviews/defect/" + defect_id
    if args.review_tool == "list_defect_reviews":
        return client.request("GET", path)
    if args.review_tool == "check_external_completion":
        return client.request("GET", path + "/external-completion")
    if args.review_tool == "complete_defect_externally":
        if not values["release_repair"]:
            values.pop("release_repair")
        try:
            return client.request("POST", path + "/complete-externally", json_body=values)
        except ApiError as exc:
            if exc.code != "defect_external_active_work":
                raise
            message = exc.detail if isinstance(exc.detail, str) else ""
            raise ApiError(ACTIVE_WORK.format(message=message, defect_id=defect_id).strip(), status=exc.status,
                code=exc.code, detail=exc.detail, request_id=exc.request_id) from exc
    return client.request("POST", path + "/" + args.review_action, json_body=values)


COMMANDS = []
for action, tool, grant, model in [
    ("queue", "list_defect_review_queue", "queue.list", Queue),
    ("history", "list_defect_reviews", "list", History),
    ("approve", "approve_defect_review", "approve", Decision),
    ("reject", "reject_defect_review", "reject", Decision),
    ("outside-check", "check_external_completion", "external_completion.get", History),
    ("complete-externally", "complete_defect_externally", "complete_externally", OutsideRepair),
]:
    arguments = []
    for name, field in model.model_fields.items():
        options = {"help": field.description} if field.description else {}
        if name in ("limit", "offset", "vendor_workshop_id", "external_vendor_id", "dsp_contact_user_id"):
            options["type"] = "int"
        if name in ("rush_acknowledged", "is_rush", "is_critical", "override_eligibility", "accept_dsp_responsibility", "accept_out_of_fmc_cost", "release_repair"):
            options["action"] = "BooleanOptionalAction"
        if name == "additional_defect_ids":
            options["action"] = "append"
        if not field.is_required():
            options["default"] = field.default
        if name == "note":
            options["required"] = True
        positional = field.is_required() and name != "note"
        arguments.append(([name if positional else "--" + name.replace("_", "-")], options))
    COMMANDS.append({
        "command": "defect-review " + action, "tool": tool,
        "grant": "defect_reviews." + grant + ".v1", "arguments": arguments,
        "groups": [], "handler": run,
        "defaults": {"review_tool": tool, "review_action": action},
        **({"scope": "nova:read nova:write", "effect": "remote_write"}
           if action in ("approve", "reject", "complete-externally") else {}),
    })
