
"""
A1: Tests the agent action parser.
"""

from agents.action_parser import parse_agent_action


# A1: Test a valid SKIP action.
def test_parse_valid_skip_action():

    response = '{"type": "skip", "reason": "No action needed today"}'

    action = parse_agent_action(response, agent_id=9)

    assert action is not None
    assert action.agent_id == 9
    assert action.type.value == "skip"
    assert action.reason == "No action needed today"


# A1: Test invalid JSON response.
def test_parse_invalid_json():

    response = "This is not valid JSON"

    action = parse_agent_action(response, agent_id=9)

    assert action is None
