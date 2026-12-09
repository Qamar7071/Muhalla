
"""
A1: Converts an agent's JSON response into a validated Action.
"""

import json

from pydantic import ValidationError
from contracts.schemas import Action


def parse_agent_action(response: str, agent_id: int):

    try:
        # A1: Check that the LLM returned text.
        if not isinstance(response, str):
            print("Invalid agent action: Response must be text.")
            return None

        # A1: Convert JSON text into Python data.
        # Models sometimes wrap the JSON in ``` fences or add a sentence: keep the outer {...}.
        text = response.strip()
        if not text.startswith("{") and "{" in text and "}" in text:
            text = text[text.index("{"): text.rindex("}") + 1]
        action_data = json.loads(text)

        # A1: Ensure the response is a JSON object.
        if not isinstance(action_data, dict):
            print("Invalid agent action: JSON must be an object.")
            return None

        # A1: Prevent an agent from acting for another agent.
        action_data["agent_id"] = agent_id

        # A1: Validate using the shared Action schema.
        action = Action.model_validate(action_data)

        return action

    except json.JSONDecodeError as error:
        print("Invalid agent action: Invalid JSON:", error)
        return None

    except ValidationError as error:
        print("Invalid agent action: Schema validation failed:", error)
        return None

    except (TypeError, ValueError) as error:
        print("Invalid agent action:", error)
        return None
