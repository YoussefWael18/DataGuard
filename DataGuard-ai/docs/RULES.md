# Rule inventory (V4.1)

Source of truth: `src/purpose_taint.py` (propagated detector, used with `evidence_mode="conservative"` and the default API) and `src/purpose_detector.py` (legacy detector, used by the `legacy` path). Each rule's severity is listed as the code emits it. A decision is the most severe rule that fired. FAIL beats WARN, and WARN beats PASS.

## Propagated detector (`detect_propagated`)

| Rule | Severity | Meaning |
|---|---|---|
| R1P_INHERITED_FORBIDDEN | FAIL | An input inherits a forbidden purpose from a registered dataset. |
| R1_FORBIDDEN_PURPOSE | FAIL | The operation's own purpose is forbidden by policy. |
| R1B_FORBIDDEN_KEYWORD | FAIL | The purpose text contains a forbidden keyword. |
| R2_ALLOWED_PURPOSE | PASS | The purpose is allowed, and no other rule fired. A PASS is only possible when every input has a lineage record. |
| R3_MISSING_PURPOSE | WARN | No purpose was declared. |
| R3_UNRECOGNIZED_PURPOSE | WARN | The purpose text does not match a known purpose. |
| R4_RESTRICTED_FIELD | FAIL or WARN | A restricted field is used. Covers `fields_used` **and the operation's target** (V4.1 fix). Severity follows the policy's `field_violation_decision`. |
| R5_UNKNOWN_FIELD | WARN | A used field or target is not in the data. |
| R6_MISSING_LINEAGE | WARN | Lineage to a registered dataset is unknown (inherited), **or** an input named by the operation has no lineage record at all (V4.1 fix). Either way, it cannot support PASS. |
| R9_UNKNOWN_OPERATION | WARN | Operation type is not known to the prototype, **or** the runtime observation matches more than one operation (ambiguous). The ID is shared by both conditions. |
| R10_UNOBSERVED_OUTPUT | WARN | No runtime observation confirms the output, or an input's lineage is declared-only. |
| R11_FAILED_OBSERVATION | WARN | The runtime observation is `observed_failed` or `observed_incomplete`. |
| R12_UNDECLARED_RESTRICTED_FIELD | FAIL or WARN | The code read a restricted field that was not declared. Severity follows `field_violation_decision`. |
| R12_UNDECLARED_FIELD | WARN | The code read an undeclared, non-restricted field. |
| R13_UNTRACKED_ACCESS | WARN | Whole-table access, so columns read cannot be fully recorded. |

Not in the list above but emitted: `R7_UNKNOWN_PROVENANCE` and `R8_SCHEMA_CHANGE` are emitted by the legacy detector only.

## Legacy detector (`detect` in `purpose_detector.py`)

R0_DATASET_MISMATCH (FAIL), R1_FORBIDDEN_PURPOSE (FAIL), R1B_FORBIDDEN_KEYWORD (FAIL), R2_ALLOWED_PURPOSE (PASS), R3_MISSING_PURPOSE and R3_UNRECOGNIZED_PURPOSE (WARN), R4_RESTRICTED_FIELD (FAIL or WARN, includes the target since V4.1), R5_UNKNOWN_FIELD (WARN, includes the target since V4.1), R6_MISSING_LINEAGE (WARN), R7_UNKNOWN_PROVENANCE (WARN), R8_SCHEMA_CHANGE (WARN).

The legacy detector has no R9 to R13 checks, so it does not record runtime observation or undeclared access.

## Known caveats

- Some IDs are shared by more than one condition (R3, R6, R9). Machine readers must match the message text as well as the ID until IDs are split in a future version.
- The legacy path can PASS declared-only lineage. The conservative path cannot. See EVALUATION.md and CHANGELOG.md for the default change.
- R0_DATASET_MISMATCH appears in the legacy detector only. On the propagated path a dataset mismatch is refused before the run starts (`validate_operations` in `pipeline.run_pipeline` and `execute_run`), so no decision is produced for it.
