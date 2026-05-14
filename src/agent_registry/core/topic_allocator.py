"""Topic allocation for agents.

Computes deterministic group IDs from skill tags + MAC address,
and allocates unicast, multicast, and broadcast topics.
"""

import hashlib

from agent_registry.models.messages import TopicAssignment


class TopicAllocator:
    """Computes group IDs and allocates communication topics for agents."""

    BROADCAST_TOPIC = "a2a.agent.broadcast.all"

    def compute_group_id(self, skill_tags: list[str], mac: str) -> str:
        """Compute a deterministic group ID from sorted unique skill tags and MAC.

        Same inputs always produce the same group_id.
        Different inputs produce different group_ids.

        Args:
            skill_tags: List of skill tags from the agent's skills.
            mac: The agent's machine MAC address.

        Returns:
            A group ID string in the format "grp-{hash_hex_12}".
        """
        tag_key = ":".join(sorted(set(skill_tags)))
        group_seed = f"{tag_key}@{mac}"
        hash_hex = hashlib.sha256(group_seed.encode()).hexdigest()[:12]
        return f"grp-{hash_hex}"

    def allocate_topics(self, agent_id: str, group_id: str) -> TopicAssignment:
        """Allocate unicast, multicast, and broadcast topics for an agent.

        Args:
            agent_id: The agent's unique identifier.
            group_id: The computed group ID for multicast.

        Returns:
            TopicAssignment with unicast, multicast, and broadcast topics.
        """
        return TopicAssignment(
            unicast=f"a2a.agent.unicast.{agent_id}",
            multicast=[f"a2a.agent.group.{group_id}"],
            broadcast=self.BROADCAST_TOPIC,
        )
