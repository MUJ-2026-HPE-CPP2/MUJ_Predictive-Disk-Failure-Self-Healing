"""Fleet state model: nodes, drives, replication groups, and the drive
state machine (docs/design_goal.md section 21).

    HEALTHY -> DEGRADED -> PREDICTED_FAILURE -> {CORDONED, MIGRATED, DRAINED}
                                                      -> REPLACED / RECOVERED
    (HEALTHY | DEGRADED | PREDICTED_FAILURE) -> FAILED
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum


class DriveState(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    PREDICTED_FAILURE = "PREDICTED_FAILURE"
    CORDONED = "CORDONED"
    MIGRATED = "MIGRATED"
    DRAINED = "DRAINED"
    REPLACED = "REPLACED"
    RECOVERED = "RECOVERED"
    FAILED = "FAILED"


#: states that still count as "serving" capacity for quorum/last-node checks
HEALTHY_LIKE_STATES = {DriveState.HEALTHY, DriveState.DEGRADED, DriveState.PREDICTED_FAILURE}


@dataclass
class Drive:
    drive_id: str
    node_id: str
    replication_group_id: str
    state: DriveState = DriveState.HEALTHY


@dataclass
class Node:
    node_id: str
    failure_domain: str
    drive_ids: list[str] = field(default_factory=list)


@dataclass
class ReplicationGroup:
    group_id: str
    drive_ids: list[str]
    min_healthy_drives: int = 1


class FleetSimulator:
    def __init__(
        self,
        drives: list[Drive],
        nodes: list[Node],
        replication_groups: list[ReplicationGroup],
    ):
        self.drives: dict[str, Drive] = {d.drive_id: d for d in drives}
        self.nodes: dict[str, Node] = {n.node_id: n for n in nodes}
        self.replication_groups: dict[str, ReplicationGroup] = {
            g.group_id: g for g in replication_groups
        }
        self.stale_drive_ids: set[str] = set()

    def snapshot(self) -> dict:
        # Compute each node's health once, then aggregate healthy nodes per
        # failure domain. The full topology calculation is linear in the
        # number of nodes, drives, and declared replica memberships.
        node_health = {
            node_id: self._node_is_healthy(node) for node_id, node in self.nodes.items()
        }
        node_members = {node_id: set(node.drive_ids) for node_id, node in self.nodes.items()}
        healthy_nodes_by_domain: dict[str, int] = {}
        unknown_domains: set[str] = set()
        for node in self.nodes.values():
            if not node.failure_domain:
                continue
            health = node_health[node.node_id]
            if health is None:
                unknown_domains.add(node.failure_domain)
            elif health:
                healthy_nodes_by_domain[node.failure_domain] = (
                    healthy_nodes_by_domain.get(node.failure_domain, 0) + 1
                )

        # Build reverse membership indexes once. A mismatch in either
        # direction makes that whole replication group unknown.
        claimed_members_by_group: dict[str, set[str]] = {}
        for drive_id, drive in self.drives.items():
            claimed_members_by_group.setdefault(drive.replication_group_id, set()).add(drive_id)

        group_health: dict[str, tuple[set[str], int, int] | None] = {}
        for group_id, group in self.replication_groups.items():
            member_ids = set(group.drive_ids)
            valid = len(member_ids) == len(group.drive_ids)
            healthy_count = 0
            if valid:
                for member_id in member_ids:
                    member_drive = self.drives.get(member_id)
                    if member_drive is None or member_drive.replication_group_id != group_id:
                        valid = False
                        break
                    if member_drive.state in HEALTHY_LIKE_STATES:
                        healthy_count += 1
            if valid and claimed_members_by_group.get(group_id, set()) != member_ids:
                valid = False
            group_health[group_id] = (
                (member_ids, healthy_count, group.min_healthy_drives) if valid else None
            )

        drives = []
        for drive in self.drives.values():
            drive_node = self.nodes.get(drive.node_id)
            if (
                drive_node is None
                or not drive_node.failure_domain
                or drive.drive_id not in node_members.get(drive.node_id, set())
                or node_health[drive_node.node_id] is None
            ):
                last_node = None
            elif not node_health[drive_node.node_id]:
                last_node = False
            elif drive_node.failure_domain in unknown_domains:
                last_node = None
            else:
                last_node = healthy_nodes_by_domain.get(drive_node.failure_domain, 0) <= 1

            membership = group_health.get(drive.replication_group_id)
            if membership is None or drive.drive_id not in membership[0]:
                quorum_ok = None
            else:
                _, healthy_count, minimum = membership
                healthy_after = healthy_count - int(drive.state in HEALTHY_LIKE_STATES)
                quorum_ok = healthy_after >= minimum

            drives.append(
                {
                    "drive_id": drive.drive_id,
                    "node_id": drive.node_id,
                    "replication_group_id": drive.replication_group_id,
                    "state": drive.state.value,
                    "stale_telemetry": drive.drive_id in self.stale_drive_ids,
                    "is_last_healthy_node_in_domain": last_node,
                    "quorum_ok_after_action": quorum_ok,
                }
            )
        return {"fleet_snapshot_id": str(uuid.uuid4()), "drives": drives}

    def is_last_healthy_node_in_domain(self, drive_id: str) -> bool | None:
        """Return None when drive/node topology is missing or incomplete."""
        drive = self.drives.get(drive_id)
        if drive is None:
            return None
        node = self.nodes.get(drive.node_id)
        if node is None or not node.failure_domain or drive_id not in node.drive_ids:
            return None

        node_health = self._node_is_healthy(node)
        if node_health is None:
            return None
        if not node_health:
            return False

        domain_nodes = [n for n in self.nodes.values() if n.failure_domain == node.failure_domain]
        domain_health = [self._node_is_healthy(n) for n in domain_nodes]
        if any(healthy is None for healthy in domain_health):
            return None
        return sum(healthy is True for healthy in domain_health) <= 1

    def quorum_ok_after_drain(self, drive_id: str) -> bool | None:
        """Return None when replication-group membership cannot be verified."""
        drive = self.drives.get(drive_id)
        if drive is None:
            return None
        group = self.replication_groups.get(drive.replication_group_id)
        if group is None or drive_id not in group.drive_ids:
            return None

        member_ids = set(group.drive_ids)
        if len(member_ids) != len(group.drive_ids):
            return None

        # Both directions must agree: declared members must claim this group,
        # and every drive claiming this group must appear in the member list.
        claimed_members = {
            member_id
            for member_id, member in self.drives.items()
            if member.replication_group_id == group.group_id
        }
        if claimed_members != member_ids:
            return None

        healthy_after = 0
        for member_id in member_ids:
            member_drive = self.drives.get(member_id)
            if member_drive is None:
                return None
            if member_id != drive_id and member_drive.state in HEALTHY_LIKE_STATES:
                healthy_after += 1
        return healthy_after >= group.min_healthy_drives

    def _node_is_healthy(self, node: Node) -> bool | None:
        if not node.drive_ids:
            return False
        missing_drive_reference = False
        for drive_id in node.drive_ids:
            drive = self.drives.get(drive_id)
            if drive is None:
                missing_drive_reference = True
                continue
            if drive.state in HEALTHY_LIKE_STATES:
                return True
        return None if missing_drive_reference else False
