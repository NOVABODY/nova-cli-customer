from nova_cli_public import cli
from nova_cli_public.mcp import create_server
from nova_cli_public.reads import CustomerReadService


def test_cli_help_and_mcp_initialization_explain_pending_shop_acceptance():
    options = create_server(CustomerReadService(None)).create_initialization_options()
    for guidance in (cli.build_parser().format_help(), options.instructions):
        assert "Sent to the shop. Waiting for the shop to accept." in " ".join(guidance.split())
        assert "accepted_pending_scheduling" in guidance
