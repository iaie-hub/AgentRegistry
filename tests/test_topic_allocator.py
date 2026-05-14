"""Unit tests for TopicAllocator."""

from agent_registry.core.topic_allocator import TopicAllocator


class TestComputeGroupId:
    """Tests for TopicAllocator.compute_group_id."""

    def setup_method(self):
        self.allocator = TopicAllocator()

    def test_deterministic_same_inputs(self):
        """Same inputs always produce the same group_id."""
        tags = ["vm", "network"]
        mac = "AA:BB:CC:DD:EE:01"
        id1 = self.allocator.compute_group_id(tags, mac)
        id2 = self.allocator.compute_group_id(tags, mac)
        assert id1 == id2

    def test_order_independent(self):
        """Tag order does not affect the group_id (sorted internally)."""
        mac = "AA:BB:CC:DD:EE:01"
        id1 = self.allocator.compute_group_id(["vm", "network"], mac)
        id2 = self.allocator.compute_group_id(["network", "vm"], mac)
        assert id1 == id2

    def test_duplicates_ignored(self):
        """Duplicate tags are deduplicated before hashing."""
        mac = "AA:BB:CC:DD:EE:01"
        id1 = self.allocator.compute_group_id(["vm", "vm", "network"], mac)
        id2 = self.allocator.compute_group_id(["vm", "network"], mac)
        assert id1 == id2

    def test_different_tags_produce_different_ids(self):
        """Different skill tags produce different group_ids."""
        mac = "AA:BB:CC:DD:EE:01"
        id1 = self.allocator.compute_group_id(["vm", "network"], mac)
        id2 = self.allocator.compute_group_id(["model", "inference"], mac)
        assert id1 != id2

    def test_different_mac_produces_different_ids(self):
        """Different MAC addresses produce different group_ids."""
        tags = ["vm", "network"]
        id1 = self.allocator.compute_group_id(tags, "AA:BB:CC:DD:EE:01")
        id2 = self.allocator.compute_group_id(tags, "AA:BB:CC:DD:EE:02")
        assert id1 != id2

    def test_group_id_format(self):
        """Group ID follows the pattern grp-{12_hex_chars}."""
        gid = self.allocator.compute_group_id(["vm"], "AA:BB:CC:DD:EE:01")
        assert gid.startswith("grp-")
        hex_part = gid[4:]
        assert len(hex_part) == 12
        int(hex_part, 16)  # Should not raise

    def test_empty_tags(self):
        """Empty tags list still produces a valid group_id."""
        gid = self.allocator.compute_group_id([], "AA:BB:CC:DD:EE:01")
        assert gid.startswith("grp-")

    def test_same_tags_same_mac_same_group(self):
        """Two agents with same sorted skills + mac get same group_id."""
        mac = "AA:BB:CC:DD:EE:01"
        id1 = self.allocator.compute_group_id(["vm", "query", "iaas"], mac)
        id2 = self.allocator.compute_group_id(["iaas", "vm", "query"], mac)
        assert id1 == id2


class TestAllocateTopics:
    """Tests for TopicAllocator.allocate_topics."""

    def setup_method(self):
        self.allocator = TopicAllocator()

    def test_unicast_topic_pattern(self):
        """Unicast topic follows a2a.agent.unicast.{agent_id}."""
        topics = self.allocator.allocate_topics("my-agent", "grp-abc123")
        assert topics.unicast == "a2a.agent.unicast.my-agent"

    def test_multicast_topic_pattern(self):
        """Multicast topic follows a2a.agent.group.{group_id}."""
        topics = self.allocator.allocate_topics("my-agent", "grp-abc123")
        assert topics.multicast == ["a2a.agent.group.grp-abc123"]

    def test_broadcast_topic_fixed(self):
        """Broadcast topic is always a2a.agent.broadcast.all."""
        topics = self.allocator.allocate_topics("any-agent", "any-group")
        assert topics.broadcast == "a2a.agent.broadcast.all"

    def test_different_agents_different_unicast(self):
        """Different agent_ids produce different unicast topics."""
        t1 = self.allocator.allocate_topics("agent-1", "grp-x")
        t2 = self.allocator.allocate_topics("agent-2", "grp-x")
        assert t1.unicast != t2.unicast

    def test_same_group_same_multicast(self):
        """Same group_id produces same multicast topic."""
        t1 = self.allocator.allocate_topics("agent-1", "grp-same")
        t2 = self.allocator.allocate_topics("agent-2", "grp-same")
        assert t1.multicast == t2.multicast
