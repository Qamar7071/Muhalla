
"""
A1: Tests agent persona configuration.
"""

from agents.personas import AGENT_PERSONAS


# A1: Test that all 20 agent personas exist.
def test_all_20_agent_personas_exist():

    assert len(AGENT_PERSONAS) == 20


# A1: Test that every persona has a name.
def test_every_persona_has_a_name():

    for agent_id, persona in AGENT_PERSONAS.items():

        assert "name" in persona
        assert persona["name"]


# A1: Test that agent IDs are unique.
def test_agent_ids_are_unique():

    agent_ids = list(AGENT_PERSONAS.keys())

    assert len(agent_ids) == len(set(agent_ids))
