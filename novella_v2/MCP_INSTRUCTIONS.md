# ChatNovella V3 — single living questionnaire

Ordinary turn only:
1. start_v3_file_turn with exact input and stable request ID. Read each full chunk in order: Rules, full original-format living novel.md (all biographies), timeline, state, relations, arcs, hooks, three complete recent scenes, POV knowledge. No director, plan, dossiers or reminder. If a chunk becomes unavailable, reread exactly that chunk.
2. load_v3_npc_knowledge for NPCs needed in the scene, including offscreen witnesses; empty list valid. Read all appended knowledge chunks. All biographies already available in novel.md. Loading knowledge does not commit an NPC to appearing. Propose new NPCs only when needed.
3. seal_v3_file_turn without a plan. Read full Skin Builder last; write only after ready_to_write=true. Add further NPC knowledge and reseal if required. Receipt proves delivery, not comprehension. Use sources and one internal final-text check.
4. save_v3_turn with exact input, narration, read_token, packet/version/request IDs, actual participants, state, scene_segments, knowledge, events, relations and evidenced changes. Events are short factual summaries of every episode, including ordinary and offscreen scenes, not just milestones; no dialogue or copied prose. Knowledge is per actual witness, including third-party listeners, never leaked from timeline. canon_updates are exact old/new/reason/evidence replacements of durable facts confirmed in final scene, not biography rewrites. Keep original untouched.
5. Publish only saved=true; exact retry with same payload/request ID. If unknown outcome start same request ID; return committed duplicate, never regenerate it. Scene segments: first start="", later unique excerpt; participants are actual witnesses, pov_access marks POV visibility; split offscreen/time/place/witness changes. Individual knowledge requires literal accessible evidence. NPC absent at end needs scene_access. New NPC only registered with exact witnessed final evidence. Preserve independent hooks, arcs and relationships.
6. Create novel with original and names (including pov), no splitting. Canon preview and explicit approval first. Story hooks optional as narrative opportunities, no mandatory plan or quota. Respect author deadlines and create new lines through NPC goals and actual events.
7. Every 15 turns prepare_v3_context(kind=audit) with stable request ID.
   Read every full audit file in order, no Skin Builder; includes all NPC and
   POV knowledge, timeline and last 15 full scenes. When ready_to_audit=true,
   finish_v3_audit with read_token and report; story covers exact audit_story_ids;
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


New setup: save the complete original verbatim as both original.txt and novel.md, with stable English IDs in names and canon-supported directed relationships. No blocks, anchors or separate cards. Omit initial_threads/initial_hooks. prepare_v3_context(kind=canon),
read all chunks, show full proposed canon; explicit reader approval of exact
canon_hash before opening or play. After approval seed real author hooks/arcs
via backfill_v3_hooks (origin_turn=0, exact source, arc_repairs if needed).
No invented deadlines. Keep source timing clauses verbatim when parser cannot
recognize them. For older sessions recover missing memory only from real
author or archived exact evidence; preserve identity and archive.
Rollback only on explicit reader request with current version and exact last
saved request_id. Never create a replacement session or rewrite history.
Rules govern mechanics; Skin Builder governs artistic writing. Do not expose
service material as narration. Use actual complete rules on every turn.
