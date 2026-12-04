# Chatbot technical audit and implementation phases

Updated: 2026-12-01. The source-based audit found a deterministic booking dialogue with bounded LLM detail extraction, optional pgvector FAQ retrieval, Redis state, and Flask as the authoritative booking service. The strongest engineering contribution is the boundary between natural-language interpretation and transactional booking validation. Phases 1–4 established baselines, repaired dialogue and write recovery, added feasible alternatives, and measured request-path performance. Phase 5 measured a targeted FAQ normalization change and a fixed local booking workload; see the linked records for limits.

The detailed task definitions and acceptance criteria are in the [technical audit task tracker](TECHNICAL_AUDIT_TASKS.md). The [Phase 1 record](../progress/chatbot-phase-1.md) contains foundation evidence and NLP/RAG baselines; [Phase 2](../progress/chatbot-phase-2.md) covers dialogue and write recovery; [Phase 3](../progress/chatbot-phase-3.md) covers alternatives; [Phase 4](../progress/chatbot-phase-4.md) covers telemetry and event-loop responsiveness; [Phase 5](../progress/chatbot-phase-5.md) covers FAQ and booking experiments and thesis claims. These local measurements are not production results.

| Phase | Focus | Tasks | Current status |
|---|---|---|---|
| 1 | Establish the foundation | TA-01, TA-03, TA-04, TA-05, TA-08 | Completed locally; see Phase 1 record |
| 2 | Improve intelligence | TA-15, TA-16, TA-06, TA-07, TA-18 | Completed locally, with TA-02 prerequisite; see Phase 2 record |
| 3 | Improve decision-making | TA-17 | Completed locally; see Phase 3 record |
| 4 | Improve reliability and performance | TA-02, TA-10, TA-11 | Completed locally; see Phases 2 and 4 records |
| 5 | Evaluate the complete system | TA-09, TA-12, TA-13, TA-14 | Completed locally; TA-14 unnecessary by measured decision; see Phase 5 record |

The phases group work by purpose rather than impose a strict execution sequence. TA-07 requires TA-02, TA-10 requires TA-11, TA-15 and TA-16 require TA-07, and TA-17 requires TA-15 and TA-16. Complete those prerequisites when needed, even if they appear in a later phase.

## Phase 1 outcome and limits

- Confirmed chat creates now carry an idempotency key. Flask stores the original response with the booking transaction, rejects changed-payload key reuse, and retries generated booking-code collisions. This protects replay of the **same keyed request**. Phase 2 subsequently added automatic reconciliation under TA-02.
- The public chat route requires an anonymous UUIDv4 bearer session ID. The browser retains it within its tab, and phone-verification tokens have a separate, bounded Redis lifetime. A disclosed session ID remains sufficient to act as that anonymous session until expiry.
- The fixed NLU baseline scored 21/30 intents correctly and 29/33 gold entity pairs; accented and unaccented Vietnamese each had 6/10 intent accuracy on this small set.
- The fixed RAG baseline against local pgvector reached Recall@5 of 0.6667 and answered 7/15 supported queries through the non-LLM fallback. All 3 unsupported queries abstained. The local chatbot had no LLM key, so generated-answer faithfulness is unmeasured.

## Phase 2 outcome and limits

- Create, modify, and cancel now save a keyed write checkpoint before calling Flask. A later turn replays the same request after an uncertain outcome; Flask stores keyed modify/cancel results in the transaction. Management replay can require renewed phone verification.
- State invariants, correction handling, and references to recent Flask-listed options are checked in conversation tests. The fixed eight-trace dialogue holdout scored 8/8 after Phase 2 versus 1/8 on the frozen dialogue baseline.
- On the 30-turn Phase 1 NLU test set, final intent accuracy rose from 21/30 to 30/30. The later 16-turn multilingual holdout reached 15/16 on its first pass and 16/16 after a targeted fix, so the final score is no longer blind. These small local sets do not establish general performance.

## Thesis interpretation

The project should claim a hybrid conversational transaction architecture, explicit dialogue state, and constraint-aware scheduling. It should describe live intent routing as rule based and LLM slot extraction as bounded. The existing planner class is not part of the live booking path. RAG and multilingual quality should be discussed using their labeled datasets, sample sizes, and limitations, with no claims beyond the measured configuration.

## Phase 5 outcome and limits

- On the fixed 18-query FAQ set, normalization raised supported fallback-answer coverage from 7/15 to 14/15 while retaining 3/3 unsupported abstentions. A new one-pass 18-query holdout rose from 6/15 to 9/15 with 3/3 abstentions. Median retrieval time on the original set was 13.943 ms baseline and 14.595 ms after the change in local repeated runs. Both sets are too small for a broad quality estimate.
- A five-case dialogue workload completed 5/5 cases in each of three runs, with state invariants checked. Two runs of selected SQLite booking, modification, and chat/Flask contract tests each passed 30/30. The local tests do not establish non-SQLite concurrency or production performance.
- The thesis now identifies the live rule-based path, optional FAQ and LLM components, SQLite default, and POS stub. The labeled results did not justify an advanced method in TA-14.
