"""Open defects: DSP decisions, attention counts, automatic sending and vans that need repair."""
import json
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from nova_cli_public import legacy_reads
from nova_cli_public.defect_reviews import History, positive_reference
from nova_cli_public.defect_routing import Reference, VehicleId
from nova_cli_public.errors import ApiError, ConsentRequired, GuidedApiError, UsageError
from nova_cli_public.repair_consent import (
    RUSH,
    call,
    check_repeat_filter,
    hide_work_ids,
    require_rush_acknowledgment,
    routed,
)
from nova_cli_public.work_order_prices import without_estimates

Positive = Annotated[int, Field(ge=1, le=2147483647)]
Offset = Annotated[int, Field(ge=0)]
Dsp = Annotated[str, Field(max_length=100, pattern=r"^(?:DSP-)?[0-9]{1,14}$"), AfterValidator(positive_reference)]
Station = Annotated[str, Field(min_length=1, max_length=20)]
KeyLocation = Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
                AfterValidator(lambda value: date.fromisoformat(value).isoformat())]
RR_ID = "rental_approval.repair_request_id from defect actionable. Do not show it to people."
# The API returns the whole actionable report, up to 10,000 rows.
MAX_REPORT_BYTES = 24 * 1024 * 1024
NO_REPEAT = "Only defects that nobody reported again."
RUSH_ACK = "The user accepts that rush starts before FMC approval and that the DSP can have to pay the full cost."
UNKNOWN = "The change outcome is unknown. Read the defect before another attempt."


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DecisionList(Strict):
    dsp_id: Dsp | None = Field(default=None, description="Site admin filter.")
    station: Station | None = Field(default=None, description="Station code of the van.")
    status: Literal["open", "answered", "closed"] = "open"
    overdue: bool | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: Offset = 0


class DecisionReference(Strict):
    request_id: Positive = Field(description="The id from decision-request list. Do not show it to people.")


class RemindAll(Strict):
    dsp_id: Dsp = Field(description="The DSP to remind about all its open requests.")


class DecisionAnswer(DecisionReference):
    answer: Literal["send", "queue", "close"] = Field(description=(
        "send: send it to a shop. queue: let it wait for the approved shop. close: it needs no action now."))
    vendor_workshop_id: Positive | None = None
    is_rush: bool | None = Field(default=None, description="Ask for rush. Needs --rush-acknowledged.")
    rush_acknowledged: bool | None = Field(default=None, description=RUSH_ACK)
    key_location: KeyLocation | None = Field(default=None, description="Where the shop can find the keys.")
    accept_out_of_fmc_cost: bool | None = Field(default=None,
        description="The user accepts the full repair cost for the DSP. Set only after explicit consent.")
    accept_outside_station: bool | None = Field(default=None,
        description="The user accepts a shop that does not serve the van's Station.")
    reason: str | None = Field(default=None, max_length=500)


class Actionable(Strict):
    dsp_id: list[Dsp] | None = Field(default=None, max_length=50,
        description="Site admins name one or more DSPs at one Station. Repeat to combine.")
    reported_since: Day | None = Field(default=None, description="First report date, YYYY-MM-DD.")
    include_body: bool | None = Field(default=None, description="Use --no-include-body to leave out Body repairs.")
    no_repeat_report: bool | None = Field(default=None, description=NO_REPEAT)
    limit: int = Field(default=50, ge=1, le=200, description="Rows to return. Without it, the CLI returns every row.")
    offset: Offset = 0


class AutoRouting(History):
    vendor_workshop_id: Positive | None = None
    external_vendor_id: Positive | None = None


class BundleFlag(History):
    remove: bool = Field(default=False, description="Remove the bundle flag instead.")


class MarkRush(History):
    rush_acknowledged: bool | None = Field(default=None, description=RUSH_ACK)
    key_location: KeyLocation = Field(description="Where the shop can find the keys.")


class RouteExternal(Strict):
    rr_id: Reference = Field(description=RR_ID)
    external_vendor_id: Positive
    dsp_contact_user_id: Positive | None = None


class RentalRejection(Strict):
    rr_id: Reference = Field(description=RR_ID)
    accept_cost: bool | None = Field(default=None,
        description="The user accepts that the DSP pays for the repair that the rental company rejected.")
    vendor_workshop_id: Positive | None = None
    external_vendor_id: Positive | None = None
    dsp_contact_user_id: Positive | None = None


class RepairSummary(Strict):
    vehicle_id: VehicleId
    history_limit: int = Field(default=10, ge=1, le=100)
    history_offset: Offset = 0


class NeedingRepair(Strict):
    dsp_id: list[Dsp] | None = Field(default=None, max_length=50, description="Site admin filter. Repeat to combine.")
    station: Station | None = Field(default=None, description="Station code. Site admins need this or --dsp-id.")
    q: str | None = Field(default=None, max_length=100, description="Part of a fleet ID, plate or VIN.")
    tile: Literal["waiting_dsp", "blocked", "rental", "with_shop", "unclear_report"] | None = Field(
        default=None, description="Who the main defect waits for. unclear_report: vans with only an unclear report.")
    critical_only: bool | None = Field(default=None, description="Only vans with an open critical defect.")
    no_repeat_report: bool | None = Field(default=None, description=NO_REPEAT)
    limit: int = Field(default=50, ge=1, le=100)
    offset: Offset = 0


SPECS = [
    # command, tool, operation, model, write, description, example
    ("decision-request list", "list_decision_requests", "decision_requests.list.v1", DecisionList, False,
     "List repairs that wait for a DSP decision, soonest reply first.", "nova decision-request list --overdue"),
    ("decision-request answer", "answer_decision_request", "decision_requests.respond.v1", DecisionAnswer, True,
     "Answer one request for your DSP: send, queue or close the repair. Site admins cannot answer.",
     "nova decision-request answer 5 --answer send --vendor-workshop-id 3"),
    ("decision-request ask", "ask_dsp_for_decision", "decision_requests.create.v1", History, True,
     "Ask the DSP to decide on one open defect with no shop. Site admins only.", "nova decision-request ask FD-7"),
    ("decision-request remind", "remind_dsp_decision", "decision_requests.remind.v1", DecisionReference, True,
     "Add one request to the DSP's next decision email, at most once in 12 hours. Site admins only.",
     "nova decision-request remind 5"),
    ("decision-request remind-all", "remind_dsp_decisions", "decision_requests.remind_all.v1", RemindAll, True,
     "Remind one DSP of all its open requests in one email, at most once in 12 hours for each. Site admins only.",
     "nova decision-request remind-all --dsp-id DSP-7"),
    ("defect actionable", "list_actionable_defects", "defects.actionable.v1", Actionable, False,
     "List open defects with who must act next and what holds each one up.", "nova defect actionable --no-repeat-report"),
    ("defect attention-count", "get_defect_attention_count", "defects.attention_count.v1", Strict, False,
     "Count the defects and reports that wait for you.", "nova defect attention-count"),
    ("defect auto-routing show", "preview_defect_auto_routing", "defects.auto_routing.get.v1", AutoRouting, False,
     "Preview automatic sending of this defect's repair group to one shop. This changes nothing.",
     "nova defect auto-routing show FD-7"),
    ("defect auto-routing enable", "enable_defect_auto_routing", "defects.auto_routing.enable.v1", AutoRouting, True,
     "Send this repair group to one shop automatically, with its open defects. DSP owners and managers only.", "nova defect auto-routing enable FD-7 --vendor-workshop-id 3"),
    ("defect auto-routing disable", "disable_defect_auto_routing", "defects.auto_routing.disable.v1", History, True,
     "Stop automatic sending of this repair group. The first shop does not change. DSP owners and managers only.",
     "nova defect auto-routing disable FD-7"),
    ("defect flag-bundle", "flag_defect_for_bundle", "defects.bundle_flag.v1", BundleFlag, True,
     "Flag an open defect for the next bundle, or remove the flag. Site admins only.", "nova defect flag-bundle FD-7"),
    ("defect-review mark-rush", "mark_defect_rush", "defect_reviews.mark_rush.v1", MarkRush, True,
     "Mark an approved defect as rush, with or without a shop. DSP only.",
     "nova defect-review mark-rush FD-7 --rush-acknowledged --key-location 'Front desk'"),
    ("defect-routing route-external", "route_repair_request_externally", "repair_requests.route_external.v1",
     RouteExternal, True, "Send an open repair request to an external vendor. DSP only.",
     "nova defect-routing route-external RR-7 --external-vendor-id 3"),
    ("defect-routing accept-rental-rejection", "accept_rental_rejection_cost",
     "repair_requests.accept_rental_rejection.v1", RentalRejection, True,
     "Accept the DSP cost of a repair that the rental company rejected, and send it to a shop. DSP only.",
     "nova defect-routing accept-rental-rejection RR-7 --accept-cost --vendor-workshop-id 3"),
    ("vehicle repair-summary", "get_vehicle_repair_summary", "vehicles.repair_summary.get.v1", RepairSummary, False,
     "Read one van's open defects, active repairs and repair history. Shops also see defects they can offer to repair.",
     "nova vehicle repair-summary VAN-7"),
    ("vehicle needing-repair", "list_vehicles_needing_repair", "vehicles.needing_repair.list.v1", NeedingRepair, False,
     "List vans with open defects or unclear reports, with what holds each one up.",
     "nova vehicle needing-repair --tile waiting_dsp"),
]
MODELS = {tool: model for _command, tool, _grant, model, *_rest in SPECS}
WRITES = {spec[1] for spec in SPECS if spec[4]}
DETAILS = {spec[0]: (spec[5], ["remote_write" if spec[4] else "remote_read"], spec[6]) for spec in SPECS}

# Existing commands keep one name. Group help says where they are.
GROUP_HELP = {
    "decision-request": "To read, approve or reject without a request, use defect-review queue, approve or reject. "
        "To compare shops, use defect-routing shops.",
    "defect": "To review defects, use defect-review queue, approve or reject. To record a repair done outside Nova Fora, "
        "use defect-review outside-check and complete-externally. To send a repair, use defect-routing shops and resume. "
        "For repairs that wait for a DSP decision, use decision-request list. For CMR quote actions, use actions list.",
    "defect-review": "To compare shops, use defect-routing shops. To send an approved repair, use defect-routing resume. "
        "For repairs that wait for a DSP decision, use decision-request list.",
    "defect-routing": "To approve a defect and send it to a shop, use defect-review approve. "
        "To send a repair group automatically, use defect auto-routing show.",
    "vehicle": "To find a van by fleet ID, plate or VIN, use search.",
}


def _number(reference):
    return int(str(reference).rsplit("-", 1)[-1])


def _check_consent(name, values):
    """Refuse a missing consent before a client can send anything."""
    require_rush_acknowledgment(values)
    if name == "mark_defect_rush" and not values.get("rush_acknowledged"):
        raise ConsentRequired(RUSH)
    if name == "accept_rental_rejection_cost" and not values.get("accept_cost"):
        raise ConsentRequired("The DSP pays for this repair. If the user accepts the cost, add --accept-cost "
                              "(accept_cost: true). Nothing was sent.")
    if name == "answer_decision_request":
        consents = ("is_rush", "accept_out_of_fmc_cost", "accept_outside_station")
        if values["answer"] != "send" and any(values.get(key) for key in consents):
            raise UsageError("Rush, cost and Station consent apply only to --answer send.")
        if values["answer"] == "close" and "vendor_workshop_id" in values:
            raise UsageError("--answer close takes no shop.")
    if values.get("vendor_workshop_id") and values.get("external_vendor_id"):
        raise UsageError("Select a workshop or an external vendor, not both.")


def _request(name, values):
    """Return method, path and the query or body."""
    if name in ("list_decision_requests", "ask_dsp_for_decision"):
        return "POST" if name in WRITES else "GET", "/decision-requests"
    if name in ("answer_decision_request", "remind_dsp_decision"):
        action = "respond" if name == "answer_decision_request" else "remind"
        return "POST", f"/decision-requests/{values.pop('request_id')}/{action}"
    if name in ("preview_defect_auto_routing", "enable_defect_auto_routing"):
        return "POST" if name in WRITES else "GET", f"/defects/{values.pop('defect_id')}/auto-routing"
    if name == "disable_defect_auto_routing":
        return "DELETE", f"/defects/{values.pop('defect_id')}/auto-routing"
    if name == "remind_dsp_decisions":
        return "POST", "/decision-requests/remind-all"
    if name == "flag_defect_for_bundle":
        return "DELETE" if values.pop("remove") else "POST", f"/defects/{values.pop('defect_id')}/bundle-flag"
    if name == "mark_defect_rush":
        return "POST", f"/defect-reviews/defect/{values.pop('defect_id')}/mark-rush"
    if name == "route_repair_request_externally":
        return "POST", f"/repair-requests/{values.pop('rr_id')}/route-external"
    if name == "accept_rental_rejection_cost":
        return "POST", f"/repair-requests/{values.pop('rr_id')}/accept-rental-rejection-responsibility"
    if name == "get_vehicle_repair_summary":
        return "GET", f"/vehicles/{values.pop('vehicle_id')}/wo-summary"
    return "GET", {"list_actionable_defects": "/defects/actionable",
                   "get_defect_attention_count": "/defects/attention-count",
                   "list_vehicles_needing_repair": "/vehicles/needing-repair"}[name]


def _valid(name, value, asked):
    """Match the response to the request that was sent."""
    if name in ("list_decision_requests", "list_vehicles_needing_repair"):
        return isinstance(value["items"], list) and type(value["total"]) is int
    if name == "answer_decision_request":
        # The answer is what happened: a shop that queues its work turns send into queue.
        possible = ("close",) if asked["answer"] == "close" else ("send", "queue")
        return (value["id"], value["status"]) == (asked["request_id"], "answered") and value["answer"] in possible
    if name == "ask_dsp_for_decision":
        return type(value["id"]) is int and _number(value["defect_id"]) == _number(asked["defect_id"])
    if name == "remind_dsp_decision":
        # With no recipients, the API records no reminder and the time can be null.
        return value["id"] == asked["request_id"] and "last_reminded_at" in value
    if name == "remind_dsp_decisions":
        counts = ("reminded_count", "too_soon_count", "no_recipient_count", "email_recipient_count")
        return _number(value["dsp_id"]) == _number(asked["dsp_id"]) and all(type(value[key]) is int for key in counts)
    if name == "list_actionable_defects":
        return isinstance(value["rows"], list) and isinstance(value["summary"], dict)
    if name == "get_defect_attention_count":
        return type(value["count"]) is int and value["count"] >= 0
    if name == "preview_defect_auto_routing":
        return type(value["available"]) is bool and type(value["matching_open_count"]) is int
    if name == "enable_defect_auto_routing":
        return all(type(value[key]) is int for key in ("routed_count", "not_routed_count", "pending_count"))
    if name == "disable_defect_auto_routing":
        return value["is_on"] is False and "group" in value
    if name == "flag_defect_for_bundle":
        return (_number(value["defect_id"]) == _number(asked["defect_id"])
                and isinstance(value["bundle_flagged_at"], str))
    if name == "mark_defect_rush":
        return value["rush"] is True and type(value["waiting_for_shop"]) is bool
    if name == "get_vehicle_repair_summary":
        return value["vehicle_id"] == _number(asked["vehicle_id"]) and isinstance(value["defect_timeline"], list)
    request = value["repair_request"] if name == "route_repair_request_externally" else value
    return _number(request["id"]) == _number(asked["rr_id"]) and (
        request is value or isinstance(value["external_dispatch"], dict))


def _notice(name, value, asked):
    """Say plainly what a count or an answer means, so that nobody reads it as more than it is."""
    if name in ("ask_dsp_for_decision", "remind_dsp_decision") and value.get("email_recipient_count") == 0:
        return "Nobody at the DSP gets an email. The DSP sees the request only in Nova Fora." + (
            " The reminder was not recorded." if name == "remind_dsp_decision" else "")
    if name == "remind_dsp_decisions":
        if value["no_recipient_count"]:
            return (f"Nobody at the DSP gets an email about {value['no_recipient_count']} of the requests. "
                    "No reminder was recorded for them.")
        return None if value["reminded_count"] else "No email was sent. No request was ready for a reminder."
    if name == "answer_decision_request" and (asked["answer"], value["answer"]) == ("send", "queue"):
        return "The repair waits for the approved shop. The shop does not have an order yet."
    if name in ("preview_defect_auto_routing", "enable_defect_auto_routing"):
        parts = []
        if value.get("dsp_pays"):
            parts.append("The DSP pays for repairs of this group. Each price follows the normal quote approval.")
        reasons = [row.get("reason") for row in value.get("not_routed") or []]
        if asked.get("external_vendor_id") or "external_vendor" in reasons:
            parts.append("An external vendor gets only new repairs. A person must send the existing ones.")
        if value.get("pending_count"):
            parts.append(f"{value['pending_count']} repairs are still being sent.")
        return " ".join(parts) or None
    if name == "flag_defect_for_bundle" and value.get("bundle_blocked_reasons"):
        return "The flag is saved, but the defect cannot go into a bundle now. See bundle_blocked_reasons."
    return None


def _cut_notice(offset, shown, total, truncated):
    """Say plainly when the caller does not have every row."""
    parts = []
    if shown and offset + shown < total:
        parts.append(f"This is not the full report: rows {offset + 1} to {offset + shown} of {total}. "
                     f"Use offset {offset + shown} for more.")
    elif not shown and total:
        parts.append(f"No rows at this offset. The report has {total} rows.")
    if truncated:
        parts.append("Nova Fora also cut the report at its row cap, so older defects are missing. "
                     "Use fewer DSPs or a later --reported-since.")
    return " ".join(parts) or None


def _page(report, limit, offset):
    """The API returns the whole report and has no page parameter. No limit keeps every row."""
    found = report["rows"]
    rows = found[offset:None if limit is None else offset + limit]
    end = offset + len(rows)
    return {**report, "rows": rows, "total_rows": len(found), "offset": offset, "limit": limit,
            "next_offset": end if rows and end < len(found) else None,
            "notice": _cut_notice(offset, len(rows), len(found), report["summary"].get("truncated") is True)}


def without_summary_estimates(value):
    """Leave out estimates, but keep the real invoice amounts."""
    invoices = {"cmr_invoices": value["cmr_invoices"]} if "cmr_invoices" in value else {}
    return {**without_estimates(value, {"active_estimate", "estimated_total"}), **invoices}


def execute(client, name, arguments, *, complete=False):
    model = MODELS[name]
    values = model.model_validate(arguments).model_dump(exclude_none=True)
    asked = dict(values)
    _check_consent(name, values)
    method, path = _request(name, values)
    limit, offset = (values.pop("limit"), values.pop("offset")) if model is Actionable else (None, 0)
    payload = {} if not values else {"json_body" if method == "POST" else "query": values}
    if model is Actionable:
        payload["max_bytes"] = MAX_REPORT_BYTES
    try:
        value = call(client, method, path, fields=model.model_fields, defect_id=asked.get("defect_id"), **payload)
    except ApiError as exc:
        if exc.status == 422 and name in ("list_actionable_defects", "list_vehicles_needing_repair"):
            raise GuidedApiError("Nova refused these filters. Site admins must add --dsp-id"
                + (" or --station." if name == "list_vehicles_needing_repair" else
                   ". Combined DSPs must be at one Station."),
                status=exc.status, code=exc.code, detail=exc.detail, request_id=exc.request_id) from exc
        if model is Actionable and exc.status is None and "too large" in str(exc):
            raise GuidedApiError("The report is too large. Use fewer DSPs or a later --reported-since.",
                                 code="response_too_large") from exc
        raise
    if asked.get("remove") and value is None:
        # The API confirms a removal with an empty 204 response.
        return {"defect_id": asked["defect_id"], "bundle_flagged_at": None}
    try:
        valid = not asked.get("remove") and _valid(name, value, asked)
        json.dumps(value, allow_nan=False)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        valid = False
    if not valid:
        raise ApiError(UNKNOWN, code="outcome_unknown") if name in WRITES else ApiError("Invalid open-defect response.")
    if name == "list_actionable_defects":
        check_repeat_filter(value, asked.get("no_repeat_report"))
        value = _page(value, None if complete else limit, offset)
    if notice := _notice(name, value, asked):
        value = {**value, "notice": notice}
    if name == "route_repair_request_externally":
        value = {**routed(value["repair_request"]), "outcome": "sent_to_external_vendor",
                 "external_dispatch": value["external_dispatch"]}
    elif name == "accept_rental_rejection_cost":
        value = routed(value)
    # The rental commands need this reference. It is never display text.
    return hide_work_ids(value, rental_reference=name == "list_actionable_defects")


def run(args):
    name = args.open_defects_tool
    arguments = {key: getattr(args, key) for key in MODELS[name].model_fields if hasattr(args, key)}
    complete = name == "list_actionable_defects" and arguments["limit"] is None
    if complete:
        del arguments["limit"]
    return execute(legacy_reads.client_from_args(args), name, arguments, complete=complete)


def _arguments(model):
    result = []
    for name, field in model.model_fields.items():
        positional = name in ("request_id", "defect_id", "rr_id", "vehicle_id")
        options = {"help": field.description} if field.description else {}
        if name in ("request_id", "limit", "offset", "history_limit", "history_offset", "vendor_workshop_id",
                    "external_vendor_id", "dsp_contact_user_id"):
            options["type"] = "int"
        elif name in ("overdue", "include_body"):
            options["action"] = "BooleanOptionalAction"
        elif name in ("is_rush", "rush_acknowledged", "accept_out_of_fmc_cost", "accept_outside_station", "accept_cost",
                      "critical_only", "no_repeat_report", "remove"):
            options["action"] = "store_true"
        elif name == "dsp_id" and model in (Actionable, NeedingRepair):
            options["action"] = "append"
        elif name in ("answer", "status", "tile"):
            options["choices"] = {"answer": ["send", "queue", "close"], "status": ["open", "answered", "closed"],
                                  "tile": ["waiting_dsp", "blocked", "rental", "with_shop", "unclear_report"]}[name]
        if not field.is_required():
            options["default"] = None if model is Actionable and name == "limit" else field.default
        elif not positional:
            options["required"] = True
        if name == "is_rush":
            options["dest"] = "is_rush"
        flags = [name] if positional else ["--rush", "--is-rush"] if name == "is_rush" else ["--" + name.replace("_", "-")]
        result.append((flags, options))
    return result


COMMANDS = [{
    "command": command, "tool": tool, "grant": grant, "description": description,
    "scope": "nova:read nova:write" if write else "nova:read", "effect": "remote_write" if write else "remote_read",
    "arguments": _arguments(model), "groups": [], "handler": run, "defaults": {"open_defects_tool": tool},
} for command, tool, grant, model, write, description, _example in SPECS]
