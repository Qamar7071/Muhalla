
"""
Mohalla: Reusable tool-calling loop for AI agents.

The agent can:
1. Receive an observation and available tools.
2. Request tool execution.
3. Receive tool results.
4. Repeat for a maximum of 3 rounds.
5. Generate its final response without calling more tools.
"""

from langchain_core.messages import HumanMessage, ToolMessage


def run_tool_calling_loop(
    llm,
    context: str,
    tools: list,
    max_rounds: int = 3
):
    """
    Runs an LLM tool-calling loop.

    Args:
        llm: LangChain chat model.
        context: Agent prompt and observation.
        tools: Available LangChain tools.
        max_rounds: Maximum tool execution rounds.

    Returns:
        Final LLM response.
    """

    if not tools:
        return llm.invoke(context)

    # Create a lookup dictionary for available tools.
    tool_map = {
        tool.name: tool
        for tool in tools
    }

    # Allow the LLM to request these tools.
    llm_with_tools = llm.bind_tools(tools)

    messages = [
        HumanMessage(content=context)
    ]

    # Run maximum 3 tool-calling rounds.
    for round_number in range(max_rounds):

        response = llm_with_tools.invoke(messages)

        messages.append(response)

        # No tool requested: agent has produced its answer.
        if not response.tool_calls:
            return response

        # Execute every requested tool.
        for tool_call in response.tool_calls:

            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            tool_call_id = tool_call["id"]

            if tool_name not in tool_map:
                result = f"Error: Tool '{tool_name}' is unavailable."

            else:
                try:
                    result = tool_map[tool_name].invoke(tool_args)
                except Exception as error:
                    result = f"Tool execution failed: {error}"

            # Send the result back to the LLM.
            messages.append(
                ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call_id
                )
            )

    # Tool rounds finished: request a final response.
    messages.append(
        HumanMessage(
            content=(
                "Tool calling limit reached. "
                "Do not call any more tools. "
                "Return your final response now."
            )
        )
    )

    return llm.invoke(messages)
