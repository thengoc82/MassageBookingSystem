# Chatbot technical audit and implementation phases

Updated: 2026-12-01. The source-based audit found a deterministic booking dialogue with bounded LLM detail extraction, optional pgvector FAQ retrieval, Redis state, and Flask as the authoritative booking service. The strongest engineering contribution is the boundary between natural-language interpretation and transactional booking validation. Phase 1 measured multilingual intent and retrieval gaps; Phase 2 addressed the measured dialogue gaps and added uncertain-write reconciliation. Retrieval coverage and system-level performance remain to be evaluated and improved.

The detailed task definitions and acceptance criteria are in the [technical audit task tracker](TECHNICAL_AUDIT_TASKS.md). The [Phase 1 record](../progress/chatbot-phase-1.md) contains foundation evidence and NLP/RAG baselines; the [Phase 2 record](../progress/chatbot-phase-2.md) contains dialogue and write-recovery results. These local measurements are not production results.

| Phase | Focus | Tasks | Current status |
|---|---|---|---|
| 1 | Establish the foundation | TA-01, TA-03, TA-04, TA-05, TA-08 | Completed locally; see Phase 1 record |
| 2 | Improve intelligence | TA-15, TA-16, TA-06, TA-07, TA-18 | Completed locally, with TA-02 prerequisite; see Phase 2 record |
| 3 | Improve decision-making | TA-17 | Proposed |
| 4 | Improve reliability and performance | TA-02, TA-10, TA-11 | TA-02 completed locally; TA-10 and TA-11 proposed |
| 5 | Evaluate the complete system | TA-09, TA-12, TA-13, TA-14 | Proposed |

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
