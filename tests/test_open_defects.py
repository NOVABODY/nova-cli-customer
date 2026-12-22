import asyncio
import json
from inspect import signature

import pytest
from mcp import types
from pydantic import ValidationError

from nova_cli_public import cli, legacy_reads, legacy_writes, open_defects
from nova_cli_public.client import ApiClient
from nova_cli_public.delegated import OPERATIONS, WRITE_OPERATIONS
from nova_cli_public.errors import ApiError, ConsentRequired, GuidedApiError, UsageError
from nova_cli_public.mcp import create_server
from nova_cli_public.reads import CustomerReadService
from nova_cli_public.write_routes import WRITE_ROUTES

KEY = "12345678-1234-4234-8234-123456789abc"


class Client:
    def __init__(self, value=None, error=None):
        self.value, self.error, self.calls = value, error, []

    def request(self, method, path, **kwargs):
        signature(ApiClient.request).bind(self, method, path, **kwargs)
        self.calls.append((method, path, kwargs))
        if self.error:
            raise self.error
        return self.value


def run_cli(monkeypatch, client, argv):
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: client)
    monkeypatch.setattr(legacy_writes, "client_from_args", lambda args: client)
    args = cli.build_parser().parse_args(argv)
    return args.handler(args)


def call_mcp(client, tool, arguments):
    server = create_server(CustomerReadService(client))
    return asyncio.run(server.request_handlers[types.CallToolRequest](types.CallToolRequest(
        method="tools/call", params=types.CallToolRequestParams(name=tool, arguments=arguments)))).root


ANSWERED = {"id": 5, "status": "answered", "answer": "send"}
CASES = [
    ("decision-request list --overdue --station TST1", "list_decision_requests", {"overdue": True, "station": "TST1"},
     "GET", "/decision-requests", {"query": {"overdue": True, "station": "TST1", "status": "open", "limit": 50, "offset": 0}},
     {"items": [], "total": 0}),
    ("decision-request answer 5 --answer send --vendor-workshop-id 3 --accept-outside-station", "answer_decision_request",
     {"request_id": 5, "answer": "send", "vendor_workshop_id": 3, "accept_outside_station": True},
     "POST", "/decision-requests/5/respond",
     {"json_body": {"answer": "send", "vendor_workshop_id": 3, "accept_outside_station": True}}, ANSWERED),
    ("decision-request ask FD-7", "ask_dsp_for_decision", {"defect_id": "FD-7"}, "POST", "/decision-requests",
     {"json_body": {"defect_id": "FD-7"}}, {"id": 5, "defect_id": "FD-00007"}),
    ("decision-request remind 5", "remind_dsp_decision", {"request_id": 5}, "POST", "/decision-requests/5/remind", {},
     {"id": 5, "last_reminded_at": "2026-12-22T12:00:00Z"}),
    ("defect actionable --dsp-id 2 --reported-since 2026-12-01 --no-include-body", "list_actionable_defects",
     {"dsp_id": ["2"], "reported_since": "2026-12-01", "include_body": False}, "GET", "/defects/actionable",
     {"query": {"dsp_id": ["2"], "reported_since": "2026-12-01", "include_body": False}, "max_bytes": 24 * 1024 * 1024}, {"rows": [], "summary": {}}),
    ("defect attention-count", "get_defect_attention_count", {}, "GET", "/defects/attention-count", {}, {"count": 2}),
    ("defect auto-routing show FD-7", "preview_defect_auto_routing", {"defect_id": "FD-7"}, "GET",
     "/defects/FD-7/auto-routing", {}, {"available": True, "matching_open_count": 2}),
    ("defect auto-routing enable FD-7 --vendor-workshop-id 3", "enable_defect_auto_routing",
     {"defect_id": "FD-7", "vendor_workshop_id": 3}, "POST", "/defects/FD-7/auto-routing",
     {"json_body": {"vendor_workshop_id": 3}}, {"routed_count": 1, "not_routed_count": 0, "pending_count": 0}),
    ("defect auto-routing disable FD-7", "disable_defect_auto_routing", {"defect_id": "FD-7"}, "DELETE",
     "/defects/FD-7/auto-routing", {}, {"group": "AMR", "is_on": False, "current_shop_name": "Test Shop"}),
    ("decision-request remind-all --dsp-id DSP-7", "remind_dsp_decisions", {"dsp_id": "DSP-7"}, "POST",
     "/decision-requests/remind-all", {"json_body": {"dsp_id": "DSP-7"}},
     {"dsp_id": "DSP-0007", "reminded_count": 2, "too_soon_count": 1, "no_recipient_count": 0, "email_recipient_count": 3}),
    ("defect flag-bundle FD-7", "flag_defect_for_bundle", {"defect_id": "FD-7"}, "POST", "/defects/FD-7/bundle-flag", {},
     {"defect_id": "FD-00007", "bundle_flagged_at": "2026-12-22T12:00:00Z"}),
    ("defect flag-bundle FD-7 --remove", "flag_defect_for_bundle", {"defect_id": "FD-7", "remove": True}, "DELETE",
     "/defects/FD-7/bundle-flag", {}, None),
    ("defect-review mark-rush FD-7 --rush-acknowledged --key-location Desk", "mark_defect_rush",
     {"defect_id": "FD-7", "rush_acknowledged": True, "key_location": "Desk"}, "POST",
     "/defect-reviews/defect/FD-7/mark-rush", {"json_body": {"rush_acknowledged": True, "key_location": "Desk"}},
     {"rush": True, "waiting_for_shop": False}),
    ("defect-routing route-external RR-7 --external-vendor-id 3", "route_repair_request_externally",
     {"rr_id": "RR-7", "external_vendor_id": 3}, "POST", "/repair-requests/RR-7/route-external",
     {"json_body": {"external_vendor_id": 3}}, {"repair_request": {"id": "RR-00007"}, "external_dispatch": {}}),
    ("defect-routing accept-rental-rejection RR-7 --accept-cost", "accept_rental_rejection_cost",
     {"rr_id": "RR-7", "accept_cost": True}, "POST", "/repair-requests/RR-7/accept-rental-rejection-responsibility",
     {"json_body": {"accept_cost": True}}, {"id": "RR-00007"}),
    ("vehicle repair-summary VAN-7", "get_vehicle_repair_summary", {"vehicle_id": "VAN-7"}, "GET",
     "/vehicles/VAN-7/wo-summary", {"query": {"history_limit": 10, "history_offset": 0}},
     {"vehicle_id": 7, "defect_timeline": []}),
    ("vehicle needing-repair --tile waiting_dsp --no-repeat-report", "list_vehicles_needing_repair",
     {"tile": "waiting_dsp", "no_repeat_report": True}, "GET", "/vehicles/needing-repair",
     {"query": {"tile": "waiting_dsp", "no_repeat_report": True, "limit": 50, "offset": 0}}, {"items": [], "total": 0}),
]


@pytest.mark.parametrize("command,tool,arguments,method,path,kwargs,value", CASES)
def test_cli_and_mcp_send_the_same_request(monkeypatch, command, tool, arguments, method, path, kwargs, value):
    client = Client(value)
    run_cli(monkeypatch, client, command.split())
    CustomerReadService(client).run(tool, arguments)
    assert client.calls == [(method, path, kwargs)] * 2


def test_bundle_flag_removal_reports_no_flag(monkeypatch):
    expected = {"defect_id": "FD-7", "bundle_flagged_at": None}
    client = Client()
    assert run_cli(monkeypatch, client, ["defect", "flag-bundle", "FD-7", "--remove"]) == expected
    arguments = {"defect_id": "FD-7", "remove": True}
    assert call_mcp(client, "flag_defect_for_bundle", arguments).structuredContent == expected
    client.value = {"defect_id": "FD-7"}
    result = call_mcp(client, "flag_defect_for_bundle", arguments)
    assert result.structuredContent["error"]["code"] == "outcome_unknown"
    assert WRITE_ROUTES["DELETE", r"/defects/(?:FD-)?[0-9]{1,14}/bundle-flag"] == "defects.bundle_flag.v1"


def test_every_operation_has_a_grant_and_a_case():
    assert {case[1] for case in CASES} == set(open_defects.MODELS)
    for _command, _tool, grant, _model, write, *_rest in open_defects.SPECS:
        assert grant in OPERATIONS and (grant in WRITE_OPERATIONS) is write


@pytest.mark.parametrize("command,tool,arguments,flag", [
    ("decision-request answer 5 --answer send --rush", "answer_decision_request",
     {"request_id": 5, "answer": "send", "is_rush": True}, "--rush-acknowledged"),
    ("defect-routing resume RR-7 --vendor-workshop-id 3 --rush", "route_repair_request",
     {"rr_id": "RR-7", "vendor_workshop_id": 3, "is_rush": True}, "--rush-acknowledged"),
    ("defect-review approve FD-7 --rush", "approve_defect_review", {"defect_id": "FD-7", "is_rush": True},
     "--rush-acknowledged"),
    ("defect-review approve FD-7 --is-rush --no-rush-acknowledged", "approve_defect_review",
     {"defect_id": "FD-7", "is_rush": True, "rush_acknowledged": False}, "--rush-acknowledged"),
    ("defect-review mark-rush FD-7 --key-location Desk", "mark_defect_rush",
     {"defect_id": "FD-7", "key_location": "Desk"}, "--rush-acknowledged"),
    ("defect-routing accept-rental-rejection RR-7", "accept_rental_rejection_cost", {"rr_id": "RR-7"}, "--accept-cost"),
])
def test_missing_consent_sends_nothing(monkeypatch, command, tool, arguments, flag):
    client = Client()
    with pytest.raises(ConsentRequired) as error:
        run_cli(monkeypatch, client, command.split())
    assert flag in str(error.value)
    result = call_mcp(client, tool, arguments)
    assert result.structuredContent == {"error": {"code": "consent_required"}}
    assert flag in result.content[0].text and client.calls == []


@pytest.mark.parametrize("extra", [["--no-input"], []])
def test_missing_consent_is_a_usage_error_in_main(monkeypatch, capsys, extra):
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: pytest.fail("No client is needed"))
    code = cli.main([*extra, "defect-routing", "resume", "RR-7", "--vendor-workshop-id", "3", "--rush"])
    assert code == UsageError.exit_code
    assert "--rush-acknowledged" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [
    {"request_id": 5, "answer": "queue", "is_rush": True, "rush_acknowledged": True},
    {"request_id": 5, "answer": "queue", "accept_out_of_fmc_cost": True},
    {"request_id": 5, "answer": "close", "vendor_workshop_id": 3},
])
def test_consent_only_applies_to_send(arguments):
    client = Client()
    result = call_mcp(client, "answer_decision_request", arguments)
    assert result.isError and "--answer" in result.content[0].text and client.calls == []


@pytest.mark.parametrize("tool,arguments", [
    ("answer_decision_request", {"request_id": 0, "answer": "send"}),
    ("answer_decision_request", {"request_id": 5, "answer": "approve"}),
    ("answer_decision_request", {"request_id": 5, "answer": "send", "rush_acknowledged": "true"}),
    ("mark_defect_rush", {"defect_id": "FD-7", "rush_acknowledged": True}),
    ("mark_defect_rush", {"defect_id": "FD-7", "rush_acknowledged": True, "key_location": " "}),
    ("list_actionable_defects", {"reported_since": "2026-02-30"}),
    ("get_vehicle_repair_summary", {"vehicle_id": "../7"}),
    ("approve_defect_review", {"defect_id": "FD-7", "release_repair": True}),
    ("reject_defect_review", {"defect_id": "FD-7", "is_rush": True}),
])
def test_invalid_arguments_send_nothing(tool, arguments):
    client = Client()
    with pytest.raises((ValidationError, ValueError)):
        CustomerReadService(client).run(tool, arguments)
    assert client.calls == []


def refusal(code, status=409, detail="The API reason."):
    return ApiError("API request failed", status=status, code=code, detail=detail)


@pytest.mark.parametrize("tool,arguments,error,text", [
    ("approve_defect_review", {"defect_id": "FD-7"}, refusal("out_of_fmc_routing_cost_required"),
     "--accept-out-of-fmc-cost (accept_out_of_fmc_cost: true)"),
    ("approve_defect_review", {"defect_id": "FD-7"}, refusal("defect_workshop_outside_station"),
     "--accept-outside-station"),
    ("approve_defect_review", {"defect_id": "FD-7"}, refusal("rental_dsp_ack_required"), "--accept-dsp-responsibility"),
    ("route_repair_request", {"rr_id": "RR-7", "vendor_workshop_id": 3}, refusal("out_of_fmc_routing_cost_required"),
     "--accept-out-of-fmc-cost"),
    ("route_repair_request", {"rr_id": "RR-7", "vendor_workshop_id": 3}, refusal("defect_workshop_outside_station"),
     "Select another shop"),
    ("reject_defect_review", {"defect_id": "FD-7"}, refusal("defect_external_active_work"), "outside-check FD-7"),
    ("approve_defect_review", {"defect_id": "FD-7"}, refusal("dsp_routing_required", 403), "The DSP must decide"),
    ("answer_decision_request", {"request_id": 5, "answer": "send"}, refusal("decision_shop_required"),
     "Nothing was sent, and the request stays open"),
    ("answer_decision_request", {"request_id": 5, "answer": "queue"}, refusal("decision_queue_shop_required"), "has a queue"),
    ("ask_dsp_for_decision", {"defect_id": "FD-7"}, refusal("decision_dsp_plan_required"), "No request was opened"),
    ("ask_dsp_for_decision", {"defect_id": "FD-7"}, refusal("decision_no_shop"), "The API reason. No request was opened"),
    ("answer_decision_request", {"request_id": 5, "answer": "send"}, refusal("decision_body_repair_required"),
     "the request stays open. Use nova body-repair create"),
    ("answer_decision_request", {"request_id": 5, "answer": "queue"}, refusal("decision_body_repair_required"),
     "create_body_repair_request"),
    ("remind_dsp_decision", {"request_id": 5}, refusal("decision_request_not_open"), "open again with the same id"),
    ("create_work_order", {"vehicle_id": "VAN-7", "part": "tire", "defect_type": "worn", "reason_code": "other",
      "rush": True}, refusal("dsp_routing_required", 403), "without --rush"),
    ("list_vehicles_needing_repair", {}, refusal("validation_error", 422), "--station"),
    ("get_defect_attention_count", {}, refusal(None, 400, "invalid defect id: 'attention-count'"), "does not have"),
    ("remind_dsp_decision", {"request_id": 5}, refusal(None, 404, "Not Found"), "does not have"),
])
def test_refusals_say_what_to_do(tool, arguments, error, text):
    result = call_mcp(Client(error=error), tool, arguments)
    assert result.isError and text in result.content[0].text
    assert result.structuredContent["error"]["status"] == error.status


@pytest.mark.parametrize("argv,error", [
    (["defect-review", "approve", "FD-7"], refusal("dsp_routing_required", 403)),
    (["defect-review", "reject", "FD-7"], refusal("defect_external_active_work")),
    (["vehicle", "needing-repair"], refusal("validation_error", 422)),
    (["defect", "attention-count"], refusal(None, 404, "Not Found")),
])
def test_cli_prints_the_guidance(monkeypatch, capsys, argv, error):
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: Client(error=error))
    assert cli.main(argv) != 0
    text = capsys.readouterr().err
    assert any(word in text for word in ("The DSP must decide", "outside-check FD-7", "--station", "does not have"))


def test_missing_record_is_not_reported_as_a_missing_operation():
    error = refusal("decision_request_not_found", 404, "Decision request not found")
    with pytest.raises(ApiError) as caught:
        CustomerReadService(Client(error=error)).run("remind_dsp_decision", {"request_id": 5})
    assert not isinstance(caught.value, GuidedApiError)


@pytest.mark.parametrize("tool,arguments,value", [
    ("answer_decision_request", {"request_id": 5, "answer": "send"}, {**ANSWERED, "id": 6}),
    ("mark_defect_rush", {"defect_id": "FD-7", "rush_acknowledged": True, "key_location": "Desk"}, {}),
    ("route_repair_request_externally", {"rr_id": "RR-7", "external_vendor_id": 3}, None),
])
def test_unmatched_write_receipt_is_unknown(tool, arguments, value):
    client = Client(value)
    with pytest.raises(ApiError) as caught:
        CustomerReadService(client).run(tool, arguments)
    assert caught.value.code == "outcome_unknown" and len(client.calls) == 1


def test_results_hide_work_order_and_repair_request_ids(monkeypatch):
    value = {"vehicle_id": 7, "active_work_orders": [{"work_order_id": 9, "work_order_id_str": "WO-00009",
        "repair_request_id": 8, "status": "scheduled"}], "defect_timeline": [{"defect_id": "FD-7", "ref": "RR-00008",
        "first_reported_at": "2026-12-01T12:00:00Z"}]}
    result = run_cli(monkeypatch, Client(value), ["vehicle", "repair-summary", "VAN-7"])
    assert result["active_work_orders"] == [{"status": "scheduled"}]
    assert result["defect_timeline"] == [{"defect_id": "FD-7", "first_reported_at": "2026-12-01T12:00:00Z"}]
    assert "WO-" not in json.dumps(result) and "RR-" not in json.dumps(result)


@pytest.mark.parametrize("command,tool,path,key", [
    ("defect list", "list_defects", "/defects", "items"),
    ("defect-review queue", "list_defect_review_queue", "/defect-reviews/queue", "items"),
    ("defect actionable", "list_actionable_defects", "/defects/actionable", "rows"),
])
def test_no_repeat_filter_fails_on_an_api_that_ignores_it(monkeypatch, command, tool, path, key):
    row = {"id": "FD-7", "defect_id": "FD-7", "repeat_report_count": 0, "last_reported_at": "2026-12-01T12:00:00Z"}
    client = Client({key: [row], "total": 1, "summary": {}})
    value = run_cli(monkeypatch, client, [*command.split(), "--no-repeat-report"])
    assert value[key][0]["last_reported_at"] and client.calls[0][1] == path
    assert client.calls[0][2]["query"]["no_repeat_report"] is True
    row.pop("repeat_report_count")
    result = call_mcp(client, tool, {"no_repeat_report": True})
    assert result.structuredContent["error"]["code"] == "filter_not_supported"


def test_routing_consents_reach_the_api_only_when_given(monkeypatch):
    client = Client({"id": "RR-7", "status": "open", "work_order_ids": []})
    run_cli(monkeypatch, client, ["defect-routing", "resume", "RR-7", "--vendor-workshop-id", "3", "--rush",
        "--rush-acknowledged", "--key-location", "Desk", "--accept-out-of-fmc-cost", "--accept-dsp-responsibility"])
    assert client.calls[0][2]["json_body"] == {"vendor_workshop_id": 3, "is_rush": True, "rush_acknowledged": True,
        "key_location": "Desk", "accept_out_of_fmc_cost": True, "accept_dsp_responsibility": True}


def test_reject_can_release_the_repair(monkeypatch):
    client = Client({"id": 1})
    run_cli(monkeypatch, client, ["defect-review", "reject", "FD-7", "--reject-reason-code", "other", "--reason", "Sold",
                                  "--release-repair"])
    run_cli(monkeypatch, client, ["defect-review", "reject", "FD-7"])
    assert [call[2]["json_body"] for call in client.calls] == [
        {"reason": "Sold", "reject_reason_code": "other", "release_repair": True}, {}]


def test_repeat_report_key_is_a_uuid(monkeypatch):
    client = Client({"id": "FD-7", "vehicle_id": "VAN-7", "part": "headlight", "defect_type": "not_working"})
    argv = ["defect", "create", "--vehicle-id", "VAN-7", "--source", "maintenance_request", "--part", "headlight",
            "--defect-type", "not_working", "--repeat-report-key"]
    run_cli(monkeypatch, client, [*argv, KEY.upper()])
    assert client.calls[0][2]["json_body"]["repeat_report_key"] == KEY
    with pytest.raises(UsageError, match="--repeat-report-key"):
        run_cli(monkeypatch, client, [*argv, "again"])
    assert len(client.calls) == 1


def test_search_accepts_one_character(monkeypatch):
    client = Client({"items": []})
    run_cli(monkeypatch, client, ["search", "7"])
    assert client.calls[0][2]["query"]["q"] == "7"


@pytest.mark.parametrize("group,text", [("defect", "defect-review queue"), ("defect-review", "defect-routing shops"),
                                        ("defect-routing", "defect-review approve"), ("vehicle", "search")])
def test_group_help_points_to_the_existing_commands(capsys, group, text):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args([group, "--help"])
    assert text in " ".join(capsys.readouterr().out.split())


def report(count, **summary):
    rows = [{"defect_id": f"FD-{number:03d}", "padding": "x" * 1500} for number in range(1, count + 1)]
    return {"rows": rows, "summary": {"total": count, **summary}, "vendor_groups": []}


def test_actionable_tool_returns_one_page_of_a_large_report(monkeypatch):
    client = Client(report(1500))
    page = call_mcp(client, "list_actionable_defects", {}).structuredContent
    assert (len(page["rows"]), page["total_rows"], page["next_offset"], page["limit"]) == (50, 1500, 50, 50)
    assert page["summary"] == {"total": 1500} and "rows 1 to 50 of 1500" in page["notice"]
    last = call_mcp(client, "list_actionable_defects", {"limit": 200, "offset": 1400}).structuredContent
    assert (len(last["rows"]), last["next_offset"], last["notice"]) == (100, None, None)
    past = call_mcp(client, "list_actionable_defects", {"offset": 1500}).structuredContent
    assert past["rows"] == [] and past["next_offset"] is None and "No rows" in past["notice"]
    assert all(call[2] == {"max_bytes": 24 * 1024 * 1024} for call in client.calls)
    assert all(call_mcp(client, "list_actionable_defects", {"limit": limit}).isError for limit in (201, None))
    complete = run_cli(monkeypatch, client, ["defect", "actionable"])
    assert len(complete["rows"]) == 1500 and complete["notice"] is None
    cut = run_cli(monkeypatch, client, ["defect", "actionable", "--limit", "2", "--offset", "4"])
    assert [row["defect_id"] for row in cut["rows"]] == ["FD-005", "FD-006"] and cut["next_offset"] == 6


def test_actionable_says_when_the_api_cut_the_report_or_it_is_too_large():
    result = call_mcp(Client(report(1, truncated=True)), "list_actionable_defects", {})
    assert "older defects are missing" in result.structuredContent["notice"]
    error = ApiError("Nova returned a response that is too large.")
    result = call_mcp(Client(error=error), "list_actionable_defects", {})
    assert "--reported-since" in result.content[0].text and "page" not in result.content[0].text


REQUEST = {"id": "RR-00007", "status": "open", "routing_outcome": "bundle_queue", "bundle_workshop_id": 3,
           "bundle_routing_origin": "auto", "capacity_shops": ["Test Shop"], "work_order_ids": [9], "is_rush": False,
           "vehicle_fleet_id": "CV1", "service_station_code": "TST1", "external_dispatch": None,
           "rental_approval": {"state": "rejected", "repair_request_id": "RR-00007"}}


@pytest.mark.parametrize("command,value,outcome", [
    ("defect-routing accept-rental-rejection RR-7 --accept-cost", REQUEST, "waiting_for_approved_shop"),
    ("defect-routing route-external RR-7 --external-vendor-id 3",
     {"repair_request": REQUEST, "external_dispatch": {"id": 2, "status": "sent"}}, "sent_to_external_vendor"),
])
def test_routing_replies_hide_bundles_and_order_numbers(monkeypatch, command, value, outcome):
    result = run_cli(monkeypatch, Client(value), command.split())
    assert result["outcome"] == outcome and result["vehicle_fleet_id"] == "CV1"
    assert result["rental_approval"] == {"state": "rejected"}
    text = json.dumps(result)
    assert not any(word in text for word in ("bundle", "capacity", "RR-", "work_order"))


def test_actionable_keeps_the_reference_that_rental_commands_need():
    row = {"defect_id": "FD-7", "repair_request_id": "RR-00008", "work_order_id": 9,
           "rental_approval": {"state": "rejected", "repair_request_id": "RR-00007", "work_order_id": 9}}
    result = call_mcp(Client({"rows": [row], "summary": {}}), "list_actionable_defects", {})
    assert result.structuredContent["rows"] == [
        {"defect_id": "FD-7", "rental_approval": {"state": "rejected", "repair_request_id": "RR-00007"}}]


def test_repair_summary_tool_leaves_out_estimates_but_keeps_invoices():
    value = {"vehicle_id": 7, "kpis": {"active_estimate": "9.00", "open_defects": 1},
             "active_work": [{"estimated_total": "9.00", "status": "scheduled"}],
             "defect_timeline": [{"defect_id": "FD-7", "estimated_cost": "9.00"}],
             "cmr_invoices": [{"total_amount": "12.00"}]}
    result = call_mcp(Client(value), "get_vehicle_repair_summary", {"vehicle_id": "VAN-7"})
    assert result.structuredContent == {"vehicle_id": 7, "kpis": {"open_defects": 1},
        "active_work": [{"status": "scheduled"}], "defect_timeline": [{"defect_id": "FD-7"}],
        "cmr_invoices": [{"total_amount": "12.00"}]}


@pytest.mark.parametrize("tool,arguments", [
    ("mark_defect_rush", {"defect_id": "FD-7", "rush_acknowledged": True, "key_location": "Desk"}),
    ("flag_defect_for_bundle", {"defect_id": "FD-7"}),
])
def test_object_detail_gives_its_own_code_and_message(monkeypatch, capsys, tool, arguments):
    error = refusal("conflict", detail={"code": "defect_not_open", "message": "This defect is closed."})
    result = call_mcp(Client(error=error), tool, arguments)
    assert result.structuredContent["error"]["code"] == "defect_not_open"
    assert result.content[0].text == "This defect is closed."
    error = refusal("conflict", detail={"code": "defect_not_open", "message": "This defect is closed."})
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: Client(error=error))
    assert cli.main(["defect", "flag-bundle", "FD-7"]) == 1
    text = capsys.readouterr().err
    assert "This defect is closed." in text and "conflict" not in text


def test_object_detail_still_names_the_consent_flag():
    error = refusal("conflict", detail={"code": "defect_workshop_outside_station", "message": "Another Station."})
    result = call_mcp(Client(error=error), "approve_defect_review", {"defect_id": "FD-7"})
    assert "--accept-outside-station" in result.content[0].text


REMINDED = {"dsp_id": "DSP-0007", "reminded_count": 2, "too_soon_count": 1, "no_recipient_count": 0, 
            "email_recipient_count": 3}


@pytest.mark.parametrize("command,value,text", [
    ("decision-request ask FD-7", {"id": 5, "defect_id": "FD-007", "email_recipient_count": 0}, "Nobody at the DSP gets an email"),
    ("decision-request remind 5", {"id": 5, "last_reminded_at": None, "email_recipient_count": 0}, "was not recorded"),
    ("decision-request remind 5", {"id": 5, "last_reminded_at": "2026-12-22T12:00:00Z", "email_recipient_count": 2}, None),
    ("decision-request remind-all --dsp-id 7", {**REMINDED, "reminded_count": 0, "no_recipient_count": 2}, "about 2 of the requests"),
    ("decision-request remind-all --dsp-id 7", {**REMINDED, "reminded_count": 0}, "No email was sent"),
    ("decision-request remind-all --dsp-id 7", REMINDED, None),
    ("decision-request answer 5 --answer send", {"id": 5, "status": "answered", "answer": "queue"}, "waits for the approved shop"),
    ("defect flag-bundle FD-7", {"defect_id": "FD-007", "bundle_flagged_at": "2026-12-22T12:00:00Z",
        "bundle_blocked_reasons": ["at_shop"]}, "cannot go into a bundle now"),
    ("defect auto-routing show FD-7", {"available": True, "matching_open_count": 2, "dsp_pays": True}, "The DSP pays"),
    ("defect auto-routing enable FD-7 --external-vendor-id 3", {"routed_count": 0, "not_routed_count": 2, "pending_count": 0,
        "not_routed": [{"reason": "external_vendor", "count": 2}]}, "gets only new repairs"),
    ("defect auto-routing enable FD-7", {"routed_count": 1, "not_routed_count": 0, "pending_count": 4}, "4 repairs are still being sent"),
])
def test_results_say_plainly_what_happened(monkeypatch, command, value, text):
    result = run_cli(monkeypatch, Client(value), command.split())
    assert text in result["notice"] if text else "notice" not in result


def test_a_close_answer_never_becomes_another_answer():
    value = {"id": 5, "status": "answered", "answer": "send"}
    result = call_mcp(Client(value), "answer_decision_request", {"request_id": 5, "answer": "close"})
    assert result.structuredContent["error"]["code"] == "outcome_unknown"


def test_unclear_reports_need_no_lead_defect(monkeypatch):
    row = {"fleet_id": "CV1", "tile": "unclear_report", "lead_defect": None, "unclear_report": {"note": "Noise"},
           "unclear_report_count": 1, "decision_due": None}
    client = Client({"items": [row], "total": 1})
    result = run_cli(monkeypatch, client, ["vehicle", "needing-repair", "--tile", "unclear_report"])
    assert result["items"] == [row] and client.calls[0][2]["query"]["tile"] == "unclear_report"


def test_shop_list_help_says_who_pays(capsys):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["defect-routing", "shops", "--help"])
    assert "The DSP pays the full repair cost" in " ".join(capsys.readouterr().out.split())


def test_a_request_that_opens_again_keeps_its_id_and_takes_an_answer():
    answer = {"request_id": 5, "answer": "send", "vendor_workshop_id": 3}
    assert call_mcp(Client(error=refusal("decision_request_not_open")), "answer_decision_request", answer).isError
    row = {"id": 5, "defect_id": "FD-007", "status": "open", "answer": None, "last_reminded_at": None}
    listed = CustomerReadService(Client({"items": [row], "total": 1})).run("list_decision_requests", {})
    assert listed["items"][0]["id"] == 5 and listed["items"][0]["status"] == "open"
    reopened = Client({"id": 5, "defect_id": "FD-007", "status": "answered", "answer": "send"})
    assert not call_mcp(reopened, "answer_decision_request", answer).isError and len(reopened.calls) == 1
