"""Typed V2 MCP payloads. No Lite models, IDs, routes or credentials."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SessionId = Annotated[str, Field(pattern=r"^NV3_[0-9a-f]{24}$")]
Checksum = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
RequestId = Annotated[str, Field(min_length=1, max_length=100)]
Version = Annotated[int, Field(ge=1)]
ShortText = Annotated[str, Field(min_length=1, max_length=240)]
Status = Literal["unaware", "aware", "acquainted"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AnchorBlock(Model):
    anchor: Annotated[str, Field(min_length=1)]
    target: str


class RangeBlock(Model):
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=1)]
    target: str


class Relationships(Model):
    """Initial author-approved links; the engine supplies its immutable rule."""
    familiarity: dict[str, dict[str, Status]]
    npc_to_pov: dict[str, dict[str, Annotated[int, Field(ge=0, le=100)]]]
    npc_to_npc: dict[str, dict[str, ShortText]]


class ThreadUpdate(Model):
    id: str
    title: str
    status: Literal["not_started", "active", "closed"]
    note: str
    source: Annotated[str, Field(min_length=1)]


class HookUpdate(Model):
    """Evidence-anchored independent unresolved promise, clue or NPC goal."""
    id: str
    arc_id: str
    title: str
    kind: Literal["mystery", "commitment", "appearance", "consequence", "npc_goal", "genre"]
    status: Literal["open", "active", "blocked", "closed"]
    detail: str
    participants: list[str]
    source: Annotated[str, Field(min_length=8, max_length=500)]
    window_start: int | None = None
    window_end: int | None = None
    trigger: str | None = None


class StoryPlan(Model):
    focus_ids: list[str]
    direction: str
    world: str
    deferred: str
    priority: dict[str, str]


class HistoricalArc(Model):
    id: str
    title: str
    status: Literal["not_started", "active"]
    note: str
    source: Annotated[str, Field(min_length=8, max_length=350)]
    origin_turn: Annotated[int, Field(ge=0)]


class HistoricalHook(HookUpdate):
    """Backfilled source: 0=original canon, N=archived turn N."""
    origin_turn: Annotated[int, Field(ge=0)]
    last_turn: Annotated[int, Field(ge=0)] | None = None
    last_evidence: Annotated[str, Field(min_length=8, max_length=500)] | None = None
    reopen: bool = False
    reconcile: bool = False


class Actor(Model):
    position: Annotated[str, Field(max_length=240)]
    clothing: Annotated[str, Field(max_length=240)]
    footwear: Annotated[str, Field(max_length=240)]
    items: list[ShortText]
    physical: Annotated[str, Field(max_length=240)]
    unfinished: list[ShortText]


class State(Model):
    turn: Annotated[int, Field(ge=0)]
    datetime: str | None
    location: ShortText
    pov: Actor
    present: dict[str, Actor]
    remote: dict[str, Annotated[str, Field(min_length=1, max_length=120)]]
    objects: list[ShortText]
    unfinished: list[ShortText]


class Knowledge(Model):
    owner: str
    fact: Annotated[str, Field(min_length=1, max_length=350)]
    source: Annotated[str, Field(min_length=3, max_length=400)]


class Event(Model):
    text: Annotated[str, Field(min_length=1, max_length=350)]
    participants: list[str]
    source: Annotated[str, Field(min_length=3, max_length=400)] | None = None


class SceneSegment(Model):
    start: Annotated[str, Field(max_length=260)]
    participants: list[str]
    pov_access: bool


class FamiliarityChange(Model):
    source: str
    target: str
    status: Status
    reason: Annotated[str, Field(min_length=1, max_length=180)]


class FeelingChange(Model):
    source: str
    target: str
    metric: str | None
    value: int | str
    reason: Annotated[str, Field(min_length=1, max_length=180)]
    significant: bool = False
    evidence: Annotated[str, Field(min_length=8, max_length=260)]


class SceneAccess(Model):
    character: str
    channel: Literal["physical", "remote", "ability"]
    source: str


class ReviewCheck(Model):
    section: str
    result: Literal["pass", "not_applicable", "fail"]
    note: Annotated[str, Field(min_length=12, max_length=1200)]


class RuleCheck(Model):
    id: str
    result: Literal["pass", "not_applicable", "fail"]
    note: Annotated[str, Field(min_length=18, max_length=1200)]
    evidence: str | None = None


class NewCharacterProposal(Model):
    name: str
    display: Annotated[str, Field(min_length=1, max_length=120)]
    established_text: Annotated[str, Field(min_length=8, max_length=4000)]


class CanonUpdate(Model):
    old: Annotated[str, Field(min_length=1, max_length=1000)]
    new: Annotated[str, Field(min_length=1, max_length=1000)]
    reason: Annotated[str, Field(min_length=8, max_length=500)]
    evidence: Annotated[str, Field(min_length=8, max_length=400)]


class KnowledgeRecipient(Model):
    facts: Annotated[list[str], Field(min_length=1)]
    channel: Literal["heard", "saw", "read", "experienced", "inferred", "reported"]
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class KnowledgeReviewItem(Model):
    source: Annotated[str, Field(min_length=3, max_length=400)]
    recipients: dict[str, KnowledgeRecipient]
    excluded: dict[str, str]


class KnowledgeReviewSegment(Model):
    segment: Annotated[int, Field(ge=0)]
    note: Annotated[str, Field(min_length=3, max_length=1000)]
    items: list[KnowledgeReviewItem]


class Turn(Model):
    request_id: RequestId
    expected_version: Version
    packet_id: str
    chunk_hashes: list[Checksum] | None = None
    read_token: str | None = None
    reader_text: str
    narration: Annotated[str, Field(min_length=1, max_length=120_000)]
    participants: list[str]
    state: State
    knowledge: list[Knowledge]
    knowledge_review: list[KnowledgeReviewSegment] | None = None
    events: Annotated[list[Event], Field(min_length=1)]
    canon_updates: list[CanonUpdate] = Field(default_factory=list)
    relations: list[FamiliarityChange | FeelingChange]
    thread_updates: list[ThreadUpdate] = Field(default_factory=list)
    hook_updates: list[HookUpdate] = Field(default_factory=list)
    scene_access: list[SceneAccess] = Field(default_factory=list)
    scene_segments: list[SceneSegment] | None = None
    new_character_evidence: dict[str, Annotated[str, Field(min_length=8, max_length=4000)]] = Field(default_factory=dict)


class AuditReport(Model):
    continuity: Annotated[str, Field(min_length=1)]
    state: Annotated[str, Field(min_length=1)]
    knowledge: Annotated[str, Field(min_length=1)]
    timeline: Annotated[str, Field(min_length=1)]
    relationships: Annotated[str, Field(min_length=1)]
    story: dict[str, str] | None = None  # required for exact audit_story_ids from current packet
    long_term: Annotated[str, Field(min_length=1)] | None = None


class MemoryCompaction(Model):
    file: str
    before_sha256: Checksum
    old: Annotated[str, Field(min_length=1, max_length=36000)]
    new: Annotated[str, Field(max_length=36000)]
    reason: Annotated[str, Field(min_length=8, max_length=1000)]
    kind: Literal["compact", "correct", "retract"]
    source_turn: Annotated[int, Field(ge=1)]
    evidence: Annotated[str, Field(min_length=8, max_length=400)]


class Correction(Model):
    before_sha256: Checksum
    after: str
    reason: Annotated[str, Field(min_length=1)]
    evidence: Annotated[str, Field(min_length=8, max_length=260)] | None = None
