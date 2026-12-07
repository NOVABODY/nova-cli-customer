from inspect import signature

import pytest
from pydantic import ValidationError

from nova_cli_public import cli, legacy_reads
from nova_cli_public.client import ApiClient
from nova_cli_public.read_routes import READ_ROUTES
from nova_cli_public.reads import CustomerReadService
from nova_cli_public.write_routes import WRITE_ROUTES


class Client:
    def __init__(self):
        self.calls = []
    def request(self, method, path, **kwargs):
        signature(ApiClient.request).bind(self, method, path, **kwargs)
        self.calls.append((method, path, kwargs))
        return {"items": []}

@pytest.mark.parametrize("action,tool,arguments,path,kwargs", [
    ("approve", "approve_defect_review", {"defect_id": "FD-1", "is_rush": True, "rush_acknowledged": True}, "/defect-reviews/defect/FD-1/approve", {"json_body": {"is_rush": True, "rush_acknowledged": True}}),
    ("queue", "list_defect_review_queue", {}, "/defect-reviews/queue", {"query": {"limit": 50, "offset": 0}}),
    ("history", "list_defect_reviews", {"defect_id": "FD-1"}, "/defect-reviews/defect/FD-1", {}),
    ("approve", "approve_defect_review", {"defect_id": "FD-1", "external_vendor_id": 3, "additional_defect_ids": ["FD-2"]}, "/defect-reviews/defect/FD-1/approve", {"json_body": {"external_vendor_id": 3, "additional_defect_ids": ["FD-2"]}}),
    ("approve", "approve_defect_review", {"defect_id": "FD-1", "vendor_workshop_id": 3, "accept_out_of_fmc_cost": True, "is_rush": True, "rush_acknowledged": True}, "/defect-reviews/defect/FD-1/approve", {"json_body": {"vendor_workshop_id": 3, "accept_out_of_fmc_cost": True, "is_rush": True, "rush_acknowledged": True}}),
    ("reject", "reject_defect_review", {"defect_id": "FD-1", "reject_reason_code": "duplicate"}, "/defect-reviews/defect/FD-1/reject", {"json_body": {"reject_reason_code": "duplicate"}}),
    ("outside-check", "check_external_completion", {"defect_id": "FD-1"}, "/defect-reviews/defect/FD-1/external-completion", {}),
    ("complete-externally", "complete_defect_externally", {"defect_id": "FD-1", "note": "Fixed elsewhere"}, "/defect-reviews/defect/FD-1/complete-externally", {"json_body": {"note": "Fixed elsewhere"}}),
    ("complete-externally", "complete_defect_externally", {"defect_id": "FD-1", "note": "Fixed elsewhere", "release_repair": True}, "/defect-reviews/defect/FD-1/complete-externally", {"json_body": {"note": "Fixed elsewhere", "release_repair": True}}),
])
def test_cli_and_mcp_send_same_native_review_request(monkeypatch, action, tool, arguments, path, kwargs):
    client = Client()
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: client)
    argv = ["defect-review", action]
    if "defect_id" in arguments:
        argv.append(arguments["defect_id"])
    for key, value in arguments.items():
        if key != "defect_id":
            if value is True:
                argv += ["--" + key.replace("_", "-")]
                continue
            for item in value if isinstance(value, list) else [value]:
                argv += ["--" + key.replace("_", "-")] + ([] if item is True else [str(item)])
    args = cli.build_parser().parse_args(argv)
    args.handler(args)
    CustomerReadService(client).run(tool, arguments)
    assert client.calls == [("POST" if action in ("approve", "reject", "complete-externally") else "GET", path, kwargs)] * 2

@pytest.mark.parametrize("tool,args", [
    ("list_defect_review_queue", {"limit": 201}),
    ("list_defect_review_queue", {"dsp_id": "DSP-0"}),
    ("approve_defect_review", {"defect_id": "FD-0"}),
    ("approve_defect_review", {"defect_id": "FD-2147483648"}),
    ("approve_defect_review", {"defect_id": "1" * 101}),
    ("approve_defect_review", {"defect_id": "FD-1", "additional_defect_ids": ["FD-0"]}),
    ("list_defect_review_queue", {"offset": -1}),
    ("approve_defect_review", {"defect_id": "../1"}),
    ("approve_defect_review", {"defect_id": "FD-1", "external_vendor_id": 0}),
    ("reject_defect_review", {"defect_id": "FD-1", "reason": "x" * 501}),
    ("approve_defect_review", {"defect_id": "FD-1", "additional_defect_ids": ["FD-1"] * 101}),
    ("approve_defect_review", {"defect_id": "FD-1", "unknown": True}),
])
def test_invalid_review_arguments_do_not_call_server(tool, args):
    client = Client()
    with pytest.raises(ValidationError):
        CustomerReadService(client).run(tool, args)
    assert not client.calls

def test_review_routes_require_distinct_operation_grants():
    assert READ_ROUTES[r"/defect-reviews/queue"] == "defect_reviews.queue.list.v1"
    assert WRITE_ROUTES[("POST", r"/defect-reviews/defect/(?:FD-)?[0-9]{1,14}/approve")] == "defect_reviews.approve.v1"


def test_outside_repair_routes_have_their_own_grants():
    assert READ_ROUTES[r"/defect-reviews/defect/(?:FD-)?[0-9]{1,14}/external-completion"] == "defect_reviews.external_completion.get.v1"
    assert WRITE_ROUTES[("POST", r"/defect-reviews/defect/(?:FD-)?[0-9]{1,14}/complete-externally")] == "defect_reviews.complete_externally.v1"


def test_outside_repair_refusal_points_to_the_check(monkeypatch):
    from nova_cli_public.errors import ApiError

    class Refusing(Client):
        def request(self, method, path, **kwargs):
            super().request(method, path, **kwargs)
            raise ApiError("API request failed (409)", status=409, code="defect_external_active_work",
                           detail="This defect is still assigned to Northside Auto.")
    client = Refusing()
    monkeypatch.setattr(legacy_reads, "client_from_args", lambda args: client)
    args = cli.build_parser().parse_args(["defect-review", "complete-externally", "FD-1", "--note", "Fixed"])
    with pytest.raises(ApiError) as error:
        args.handler(args)
    assert error.value.code == "defect_external_active_work"
    assert "Northside Auto" in str(error.value) and "outside-check FD-1" in str(error.value)
