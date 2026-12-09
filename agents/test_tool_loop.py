
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from agents.tool_loop import run_tool_calling_loop


# Fake tool for testing. No real world data is changed.
@tool
def calculate_double(value: int) -> int:
    """Returns double of the given value."""
    return value * 2


class FakeLLM:

    def __init__(self):
        self.responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "calculate_double",
                        "args": {"value": 5},
                        "id": "call_1",
                        "type": "tool_call"
                    }
                ]
            ),
            AIMessage(
                content='{"type": "skip", "reason": "Tool test completed"}'
            )
        ]

        self.received_messages = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages):
        self.received_messages.append(messages)
        return self.responses.pop(0)


def test_tool_calling_loop_executes_tool():

    fake_llm = FakeLLM()

    result = run_tool_calling_loop(
        llm=fake_llm,
        context="Calculate double of 5.",
        tools=[calculate_double]
    )

    assert result.content == (
        '{"type": "skip", "reason": "Tool test completed"}'
    )

    # First call requests a tool.
    assert len(fake_llm.received_messages) == 2

    # Second call receives the tool result.
    second_call = fake_llm.received_messages[1]

    tool_results = [
        message
        for message in second_call
        if message.type == "tool"
    ]

    assert len(tool_results) == 1
    assert tool_results[0].content == "10"
    assert tool_results[0].tool_call_id == "call_1"
