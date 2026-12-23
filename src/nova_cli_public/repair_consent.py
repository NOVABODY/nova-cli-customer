"""Consent and refusal rules shared by commands that approve, route, rush or close a repair."""
import re

from nova_cli_public.errors import ApiError, ConsentRequired, GuidedApiError

RUSH = ("Rush starts the repair before FMC approval, and the DSP can have to pay the full cost. Show this risk to the "
        "user. If the user accepts it, add --rush-acknowledged (rush_acknowledged: true). Nothing was sent.")
ACTIVE_WORK = ("{message} Run nova defect-review outside-check {defect_id}. If can_release is true and the user agrees, "
               "repeat with --release-repair. Otherwise a shared repair, vendor request or body repair needs Nova Fora support.")
# Refusals that one explicit consent field resolves.
CONSENTS = {
    "out_of_fmc_routing_cost_required": "accept_out_of_fmc_cost",
    "rental_dsp_ack_required": "accept_dsp_responsibility",
    "defect_workshop_outside_station": "accept_outside_station",
}
MISSING_ROUTE = "This Nova API does not have this operation yet. Nothing was changed. Try again after the next Nova release."
MISSING_HISTORY = ("This Nova API does not support --no-repeat-report yet, so the list was not filtered. "
                   "Try again without it, or after the next Nova release.")
WORK_KEYS = {"work_order_id", "work_order_id_str", "work_order_ids", "repair_request_id", "routed_work_order_id"}


def require_rush_acknowledgment(values):
    if values.get("is_rush") and not values.get("rush_acknowledged"):
        raise ConsentRequired(RUSH)


def _missing_route(exc, path):
    # An older API reads a new fixed path, such as /defects/attention-count, as a record ID.
    return (exc.status == 404 and exc.detail == "Not Found") or exc.status == 405 or (
        exc.status == 400 and isinstance(exc.detail, str) and exc.detail.startswith("invalid ")
        and repr(path.rsplit("/", 1)[-1]) in exc.detail)


def _own_code(exc):
    """The API puts its own code inside an object detail, under a generic top-level code such as conflict."""
    code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
    return code if isinstance(code, str) else exc.code


def _guidance(exc, path, fields, defect_id):
    detail = exc.detail.get("message") if isinstance(exc.detail, dict) else exc.detail
    message = detail if isinstance(detail, str) else ""
    if _missing_route(exc, path):
        return MISSING_ROUTE
    if exc.code == "defect_external_active_work":
        return ACTIVE_WORK.format(message=message, defect_id=defect_id).strip()
    if exc.code == "dsp_routing_required" and path == "/work-orders/manual":
        return "Only the DSP can ask for a rush repair. Create the order without --rush, or ask the DSP."
    if exc.code == "dsp_routing_required":
        return ("Only the DSP can approve this repair or send it to a shop. The DSP must decide. "
                f"A site admin can ask with nova decision-request ask {defect_id or 'FD-ID'}.")
    if exc.code == "decision_shop_required":
        return (f"{message} Nothing was sent, and the request stays open. "
                "Name another shop with --vendor-workshop-id (vendor_workshop_id).")
    if exc.code == "decision_queue_shop_required":
        return (f"{message} Name an approved shop that has a queue with --vendor-workshop-id (vendor_workshop_id), "
                "or use --answer send.")
    if exc.code == "decision_dsp_plan_required":
        return f"{message} No request was opened."
    if exc.code == "decision_no_shop":
        return f"{message} No request was opened. Ask again when a shop can take this repair."
    if exc.code == "decision_body_repair_required":
        return (f"{message} Nothing was sent, and the request stays open. "
                "Use nova body-repair create (create_body_repair_request), or --answer close.")
    if exc.code == "decision_request_not_open":
        return (f"{message} Nothing was changed. Run nova decision-request list again. "
                "A request that closed because no shop could take the repair can open again with the same id.")
    if exc.code == "out_of_fmc_routing_cost_unavailable":
        return f"{message} --accept-out-of-fmc-cost needs --vendor-workshop-id."
    field = CONSENTS.get(exc.code)
    if field in fields:
        return (f"{message} Show this to the user. If the user accepts, repeat with "
                f"--{field.replace('_', '-')} ({field}: true).")
    if field:
        return f"{message} This command cannot accept that. Select another shop."
    return message if isinstance(exc.detail, dict) and message else None


def call(client, method, path, *, fields=(), defect_id=None, **kwargs):
    """Send one request. A refusal that the user can resolve says how."""
    try:
        return client.request(method, path, **kwargs)
    except ApiError as exc:
        exc.code = _own_code(exc)
        message = _guidance(exc, path, fields, defect_id)
        if message is None:
            raise
        raise GuidedApiError(message.strip(), status=exc.status, code=exc.code, detail=hide_work_ids(exc.detail),
                             request_id=exc.request_id) from exc


def check_repeat_filter(value, requested):
    """An older API ignores the unknown filter and returns every defect."""
    rows = value.get("items", value.get("rows")) if isinstance(value, dict) else None
    if requested and any(isinstance(row, dict) and "repeat_report_count" not in row for row in rows or []):
        raise GuidedApiError(MISSING_HISTORY, code="filter_not_supported")
    return value


def hide_work_ids(value, *, rental_reference=False):
    """DSP results name the defect, van and shop, never a work order or repair request."""
    if isinstance(value, dict):
        result = {key: hide_work_ids(item, rental_reference=rental_reference) for key, item in value.items()
                  if key not in WORK_KEYS
                  and not (isinstance(item, str) and re.fullmatch(r"(?:WO|RR)-[0-9]+", item))}
        approval = value.get("rental_approval")
        if rental_reference and isinstance(approval, dict) and "repair_request_id" in approval:
            result["rental_approval"]["repair_request_id"] = approval["repair_request_id"]
        return result
    if isinstance(value, list):
        return [hide_work_ids(item, rental_reference=rental_reference) for item in value]
    return value


OUTCOMES = {"work_order": "sent_to_shop", "bundle_queue": "waiting_for_approved_shop", "unassigned": "no_shop_yet"}


def routed(value):
    """A repair request without its own number, its work orders or Nova Fora's bundle plans."""
    return hide_work_ids({"outcome": OUTCOMES.get(value.get("routing_outcome")), **{key: value.get(key) for key in (
        "status", "is_rush", "vehicle_fleet_id", "service_station_code", "external_dispatch", "rental_approval")}})


def without_bundle_fields(value):
    """Keep the order numbers that a shop needs next, but not Nova Fora's bundle plans."""
    result = {key: item for key, item in value.items()
              if key not in ("bundle_workshop_id", "bundle_routing_origin", "capacity_shops")}
    if result.get("routing_outcome") == "bundle_queue":
        result["routing_outcome"] = "waiting_for_approved_shop"
    return result
