# ChatNovella V2 — file-stream protocol

Use only this ordinary-turn protocol. Legacy turn preparation, Collector and
strict scene review are disabled in this server mode. Never create
scene_context.md. Never shorten the authored Skin Builder or author cards.

1. start_v2_file_turn with exact reader_text and unique stable request_id.
   Read full content of each chunk via read_v2_chunk, in order. Rules are the
   first file, timeline second, then canon/state/relationships/arcs/hooks,
   recent scenes and director/cast. No additional bootstrap/director call.
   One chunk per execution, no client hash-only reads, filtering, large joined
   output or intermediate dossier. Server verifies hashes. Resume the same ID
   and unread indexes; if a response was lost or unavailable to the model,
   explicitly reread that chunk, not the whole packet.
2. Select possible NPCs for the NEW scene via select_v2_file_participants.
   Read complete original cards and personal knowledge for POV and selected NPCs.
   Consider all ongoing hooks, author deadlines, NPC goals, current physical
   continuity and input; do not force rotation, do not restrict to prior cast.
   For genuine new NPCs pass new_characters {name,display,established_text};
   only final witnessed text creates permanent documents. A selected candidate
   is not proof of participation. Add additional NPCs through the same tool.
3. seal_v2_file_turn with story_plan when required. Read all remaining chunks,
   full Skin Builder last. Write only when ready_to_write=true. If another NPC
   is needed after seal, select it; only new files and a resealed artistic
   tail are read. Old read_token becomes invalid. Never restart all files
   solely for another NPC. No external review tool; check final text once.
4. Save the final narration and scene-supported deltas in save_v2_turn:
   expected_version, packet_id, request_id, exact reader_text, read_token
   (not chunk_hashes), narration, actual participants, state, scene_segments,
   knowledge, events, relations, thread_updates, hook_updates, scene_access
   when necessary. Publish only saved=true. Exact save retries are idempotent.
   If outcome is unknown use start with the same request_id; a committed
   duplicate returns original narration. Never regenerate a committed turn.
5. scene_segments: first start="", subsequent start=unique exact excerpt at
   the beginning of each episode; participants are NPC witnesses, pov_access
   states whether POV can access that episode. Split when place/time/witnesses
   change, including offscreen scenes. Personal knowledge source must be an
   exact excerpt (3–400 chars) of a segment accessible to owner. Fact is one
   short line (1–350 chars). Events are director milestones with text,
   participants and exact source; include real offscreen events but no POV leak.
   An NPC absent at final state needs scene_access with exact source and channel.
   Preserve author-approved directed relationships and immutable relationship
   rules. Only actual changes; empty lists are valid. Hooks and arc updates need
   exact final evidence, preserve stable IDs and independent unresolved hooks.
   Never treat receipt, source quote or declared witnesses as semantic proof.
6. Story plan at seal: focus_ids (known hook:/arc:/window: IDs), direction,
   world, deferred, priority covering every plan_priority_ids. Do not turn
   plans into events. Respect explicit author timing; overdue is diagnostic,
   not forced appearance. Closed results remain recorded.
7. Every 15 turns prepare_v2_context(kind=audit) with stable request ID.
   Read every full audit file in order, no Skin Builder; includes all NPC and
   POV knowledge, timeline and last 15 full scenes. When ready_to_audit=true,
   finish_v2_audit with read_token and report; story covers exact audit_story_ids;
   at 60 include long_term. Correct only evidenced discrepancies.
   memory_compactions applies dated whole-block working-memory edits:
   {file,before_sha256,old,new,reason,kind,source_turn,evidence}. Use the
   file_sha256 in the audit manifest, same baseline per file. Preserve all
   valid facts, dates and sources; compact uses new="" and server packs original
   dated blocks with exact fact text, retaining source quotations in archive.
   Correct evidenced errors one block at a time; retract only false blocks.
   Raw records and original scenes are immutable; exact edits retained in
   audit log. No corrections and memory_compactions on same file.
8. History search uses index pages, next_end, and mode=full for one exact
   turn (start=end, next_offset). Never return hundreds of full scenes.
   Read any missing specific source, not the whole archive. Technical retry
   at most twice, same logical request. On changed source/instructions restart
   same ID. No preparation loops.

## Canon and durable memory


New setup: preserve complete original verbatim with ordered unique anchors or
contiguous Unicode ranges, stable English IDs and canon-supported directed
relationships. Omit initial_threads/initial_hooks. prepare_v2_context(kind=canon),
read all chunks, show full proposed canon; explicit reader approval of exact
canon_hash before opening or play. After approval seed real author hooks/arcs
via backfill_v2_hooks (origin_turn=0, exact source, arc_repairs if needed).
No invented deadlines. Keep source timing clauses verbatim when parser cannot
recognize them. For older sessions recover missing memory only from real
author or archived exact evidence; preserve identity and archive.
Rollback only on explicit reader request with current version and exact last
saved request_id. Never create a replacement session or rewrite history.
Rules govern mechanics; Skin Builder governs artistic writing. Do not expose
service material as narration. Use actual complete rules on every turn.


## Continuity extension
For new sessions physical_evidence is required for each changed actor field (e.g. pov.clothing, adrian.items) and each NPC removed from present (adrian.exit). Values are exact excerpts from final narration, 3–500 characters. Do not include unchanged fields. Persistent last-seen actor snapshots survive leaving the scene. Read context/<id>.json immediately with that actor's card and knowledge. Relationships are directed slices rather than a full world matrix; one recent scene is loaded by default, retrieve older scenes only when needed. Final header must match final state, not opening state. Existing sessions without physical_memory.json remain on legacy physical validation. No server-side semantic proof is claimed.


Use state_patch instead of state for new file-stream turns. Keys: datetime, location, pov (partial actor), present (ID to partial actor, including entrants), leave (explicit departing IDs), remote, objects, unfinished. Omitted values inherit; on place transition explicitly set objects and departures. Physical evidence still required. At creation use target locations/<id> for verbatim permanent location source ranges; include all in canon preview. Read locations/index.json and select needed location_ids via select_v2_file_participants before narration. On ending in a permanent location, location_update={id}; new recurring place adds description (literal scene text) and source; known changed objects require objects_source. Temporary places need no registry. Location descriptions are immutable; object changes are tracked separately. Do not set both state and state_patch.


The server renders final date/time, location, clothing, footwear, hair and inventory in the authored header before committing. Keep all template markers in order; terminate inventory with a newline. Actor hair is optional for older records; patch it only when established. Publish returned narration verbatim after saved=true, never the input draft. Director cast includes last known scene/location and open hook IDs. Do not infer these are NPC knowledge. Current known location is automatically selected; select other needed location IDs explicitly.
