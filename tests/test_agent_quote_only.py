import pytest
from pydantic import ValidationError

from nova_cli_public.reads import MODELS


def test_agent_line_schema_does_not_offer_estimates():
    model = MODELS['update_work_order_line_item']
    assert 'estimated_price' not in model.model_json_schema()['properties']
    with pytest.raises(ValidationError):
        model(wo_id='WO-1', line_item_id=1, estimated_price='75.00')
