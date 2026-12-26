# Checking an OSuite native v2 export offline

This guide covers signed v2 ranges with ordinary native calls and resource-signed v2 receipts (SDK 3.0.0 and Studio).
Keep three results per action. What did the workspace authorize? What did the executor report? What did the target confirm?

The text gives rules for the format. A statement after "Sample:" describes the records in `run/` only. When a step lacks an input, report it as incomplete. When a value disagrees, report it as failed. Accept a range only if nothing failed, and list what was incomplete beside the result.

## Inputs and trust
These are local filenames, as in `run/`. The table describes collection. Verification needs no network calls.

| File | Origin and role |
|---|---|
| `records.json` | `GET /api/proof/export?format=native&first=F&last=L` returns the ordered package. |
| `scope.json` | The custodian saves `{org_id,log_id,first_position,last_position}`. Use `GET /api/proof/export?format=native-log` for workspace, log UUID and latest position. Choose F and L independently. |
| `checkpoint.json` | `GET /api/proof/export?format=native-checkpoint&first=F&last=L` returns a candidate. The custodian checks it against scope and records. `osuite checkpoint witness` wraps it in a second signed envelope. Save that output. |
| `policies.json` | `GET /api/activity/policy-contexts?revisions=R1,R2` takes 1–100 signed context revisions, comma-separated or repeated. It returns `records`, `content` and `missing`. |
| `trust/keys.json` | Assemble public keys from Studio (`proof`, `checkpoint`), executor registrations (`runtimes[]`) and targets (`owners[]`). `issuers` is unused here. |
| `trust/witness.pub.pem` | Obtain the custodian's Ed25519 public key separately, along with the witnessed checkpoint. |

`keys.json` is `{proof,checkpoint,runtimes,owners,issuers}`. `proof` and `checkpoint` are key strings.
Each `runtimes[]` row has `agent_id,public_key` and may have `org_id`. Each `owners[]` row has `resource_id,public_key` and may have `evidence_class,valid_from,valid_until`.
Each `policies.json` `records[]` row is `{revision,record,first_seen_at}`. Each `content[]` row is `{kind,id,revision,content}`. `missing[]` holds revision strings that Studio could not supply.

Pin the expected scope and keys independently of the package. A key ID selects a key within that trust set.
Public keys are SubjectPublicKeyInfo (SPKI). Decode `PUBLIC KEY` PEM or standard Base64 DER.
For owners require Base64 of 44-byte Ed25519 SPKI DER. Use distinct proof, checkpoint and witness keys.
No owner may use any of those three keys. Missing, ambiguous or conflicting pins leave the signer unauthenticated.

## Bytes and hashes
`H(bytes)` is SHA-256 as 64 lowercase hex digits. Text uses UTF-8 without a BOM or added newline.
`C(x)` gives canonical JSON bytes. `J(x) = H(C(x))`. `D(x) = "sha256:" + J(x)`.
Compare JSON values by canonical bytes. Read UTF-8 JSON with unique keys. Preserve every explicit null.

- Recurse through objects. Sort raw keys lexicographically by unsigned UTF-16 code units, even numeric keys.
  Keep array order. Use `,` and `:` without spaces. Use lowercase `true`, `false` and `null`.
- Double-quote strings and keys. Escape quote and backslash as `\"` and `\\`.
  Use `\b \t \n \f \r` for those controls. Use lowercase `\uXXXX` for other U+0000–001F and lone surrogates.
  Leave other characters, including `/` and non-ASCII text, unchanged. Do no Unicode normalization.
- Use ECMAScript JSON number spelling. Read finite binary64. Write both +0 and −0 as `0`.
  Use the shortest round-trip digits, closest value then even on ties. Drop trailing fractional zeros.
  For `1e-6 <= abs(x) < 1e21` use decimal. For other nonzero values use one leading digit, lowercase `e`, explicit exponent sign and no leading exponent zeros.
- Missing keys stay absent unless a recipe supplies a default. JSON cannot contain `undefined`.
  Studio's JSON helper omits undefined object members. The runtime helper encodes explicit undefined values as null.
  Both write undefined array entries as null. Omit unused optional binding fields before encoding.

Example input `{"b": [true,null,1.50], "a": "é\n"}` becomes `{"a":"é\n","b":[true,null,1.5]}`.
Its `J` is `5a07c2fbcce4f500d811f5ddbc25dcfc23fc159ce925b60ea2aeb78f01e3d9a0`.

## Opening a signed envelope (DSSE)
Require exactly `{payloadType,payload,signatures:[{keyid,sig}]}` with one signature.
Decode `payload` to bytes P and `sig` to signature bytes. Use standard Base64 with required padding and no whitespace.
Re-encoding must give the original text. `keyid = H(public key SPKI DER)`, including the algorithm identifier.
For expected type T, require `payloadType == T`. Verify this concatenation, including the last space before P.

`UTF8("DSSEv1 " + len(UTF8(T)) + " " + T + " " + len(P) + " ") || P`

Lengths are unpadded decimal byte counts. Parse P as a JSON object. Require `C(parsed) == P`.

| Signer | Exact type T | Verification |
|---|---|---|
| Custodian | `application/vnd.osuite.witnessed-native-checkpoint.v1+json` | Ed25519 |
| Studio checkpoint | `application/vnd.osuite.native-checkpoint.v2+json` | Ed25519 |
| Studio proof | `application/vnd.in-toto+json` | Ed25519 |
| Executor | `application/vnd.osuite.native-runtime-call+json` | RSA PKCS#1 v1.5 with SHA-256 here, or Ed25519 per key |

Use plain Ed25519. With OpenSSL 3, save the message as `msg` and decoded signature as `sig`.
For `key.pem`, wrap Base64 DER at 64 columns between `-----BEGIN PUBLIC KEY-----` and `-----END PUBLIC KEY-----` lines.
For Ed25519 use `openssl pkeyutl -verify -pubin -inkey key.pem -rawin -in msg -sigfile sig`.
For RSA use `openssl dgst -sha256 -verify key.pem -signature sig msg`. Require exit status zero.

## 1. Authenticate the range
Open `checkpoint.json` with the witness key. Its payload is the signed Studio envelope, signature included.
Open it with `keys.checkpoint`. Require exactly `{schema_version,scope,count,head}`.
Require `schema_version="osuite.native_checkpoint.v2"` and exact scope equality with `scope.json`.
A safe ID matches `[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}` in full and contains no `..`.
Require a safe `org_id` and a lowercase hex UUID `log_id` (8-4-4-4-12).
F and L are inclusive positive integers at most 2^53−1. Require `1 <= count = L-F+1 <= 1000`.
Require `records.json` to be exactly `{schema_version:"osuite.native_proof_package.v2",records:[...]}` with that count.

```text
h = J(["osuite.native_checkpoint.v2", scope])
for r in records in file order:
    h = J([h, J(r)])
require h == head
```

Hash each full record including signatures. Use hex strings in each step. Never sort records.
The sample starts at `9d02058ec3d978e57186e4cd101c3d880c3869d6752e9ec6b23d689c3c91dc8d`.
After position 1 expect `6d535add7a722aafb9a26455f17aa34d95cf73f0977a0205f99e3c6e807ac62c`.
A bad signature breaks attribution. Wrong scope or count leaves the interval unverified. A wrong head means the ordered records differ.

## 2. Authenticate each record and its bundle
Require exactly `{schema_version,proof_signing,runtime_signing,payload_sha256,dsse_envelope}`.
Require `osuite.native_proof.v2` and both states `signed`. Open `dsse_envelope` with `keys.proof`.
Compare `H(P)` to `payload_sha256`. The statement has `_type = https://in-toto.io/Statement/v1`,
`predicateType = https://osuite.ai/attestations/native-tool/v2`, `subject` and `predicate`.
The predicate p carries `org_id, log_id, position, agent_id, action_id, created_at, observation, proof_bundle`.
Match org and log to scope. Require position F plus zero-based index, a safe agent ID and a unique `act_` plus 64 lowercase hex digits.
Times here use UTC `YYYY-MM-DDTHH:mm:ss.sssZ`. Positions identify registrations. Updates keep their position.

Let B = `p.proof_bundle`, A = `B.action_envelope`, K = `B.action_certificate` and S = `B.policy_snapshot`.
Their `schema_version` values are `osuite.proof_bundle.v1`, `osuite.action_envelope.v1`, `osuite.action_certificate.v1` and `osuite.policy_snapshot.v1`.
Reject legacy backfills (`B.derived_from_legacy`). Match A's org, agent and action IDs to p.
Require `A.runtime_family = sdk_tool_runtime` and `A.adapter_mode = sdk_wrapper`.
Replace `act_` by `sess_` and `tool_` for `A.runtime_session_id` and `A.tool_use_id`.

Build manifest object M with exactly these keys. Read values from B. `??` takes the first non-null, present value.

```text
actionEnvelope = action_envelope       riskResult = risk_result
policySnapshot = policy_snapshot       actionCertificate = action_certificate
routeDecision = route_decision ?? K.route_decision ?? S.effective_decision
copy unchanged: approvals, approval_receipts, runtime_receipts, external_verifier_refs
copy unchanged: attestation, execution, outcome
```

For approvals, both receipt lists and external_verifier_refs, use `[]` if absent or non-array. Default other missing values to null.
Require `D(M)` in `B.manifest.digest`, `B.integrity.manifest_digest` and `B.integrity.bundle_digest`.
Require `subject` to equal `[{name:p.action_id,digest:{sha256:J(M)}}]`.

Use K's own five members. Its action envelope can predate the vote.
`action_envelope, risk_result, uncertainty_result, policy_snapshot, evidence_summary` map respectively to
`action_digest, risk_digest, uncertainty_digest, policy_digest, evidence_digest` in `K.integrity_references`.
Each is `D(member ?? {})`. Form a new object with the values of those five members under their original snake_case names (default null)
and `route_decision` from K. Use the members themselves, not their digests. Its `D` must equal `certificate_digest` in both `K.integrity_references` and `B.integrity`.
Exclude `audit_allocation` and all other extras here. M still includes the entire K.
Match K's policy, risk and route to B. Match `S.effective_decision` to the route.
Compare both envelopes on org_id, agent_id, action_id, runtime_session_id, tool_use_id, action_type, declared_goal, target_systems, input_summary, native_resource, native_runtime_signing and cava.
Failure here means the statement, registration or decision evidence does not agree with its signed references.

## 3. Rebuild the registered call and verify the executor
Keep `A.input_summary` as a string in all parent hashes. Parse a copy. Let m be its `osuite_native_call`.
Require `m.schema_version = osuite.native_tool_call.v1`. Compare these three bare hashes with m.

- `input_digest = J({tool_name:name,tool_input:args})` using the original name and full native arguments.
- `operation_digest = H(UTF8(operationId))` without JSON quotes. This ID is distinct from `action_id`.
- `binding_digest = J(binding)`. Start with `{name,revision,description}` from the original mapping.
  Use the complete description before Studio adds fields. Its `input_summary` is an object.
  For an owner add `nativeResource` equal to `A.native_resource` minus `input_digest`.
  It contains `resource_id,key_id,receipt_schema` here. Omit absent options entirely.

A checker for other tools needs its own version of this mapping. Get it from whoever registered the tools.

Sample: remove `osuite_native_call`, `runtime_family` and `adapter_mode` from the parsed summary to get args.
Use `name=A.action_type` even when `A.tool_name` is null. Use `operationId=args.ticket` and `revision="fleet-v1"`.
Use exactly `description={action_type:name,declared_goal:name,systems_touched:A.target_systems,reversible:true,input_summary:args}`.
No other binding fields occur here.

For other mappings, add these fields before hashing if configured. Sample: none of the seven records has them.

- `amountMapping` is the amount mapping `{path,currency,unit:"minor"}`. `businessKey` is its own `{path}`. Paths are key arrays.
- `target` is the resolved reader descriptor (`{connector,visibilityMs,reviewerId}` for a standard reader).
- `entry={entryId,approvalSource,tool:name}` comes from coverage. For documents add `documentClaim={numberPath,revisionPath}` and `document={number,revision}` read at those argument paths.
- Add `delegationRequired:true` for delegation, `principalDelegation={resourceId,objectPath}` for principal delegation,
  and `recovery={revision,resourceId,contract}` for recovery. These extensions need separate claim checks outside this profile.

Match m's input hash to `A.native_resource.input_digest` and `A.tool_input_digest` when present. Sample: position 6 lacks the latter.
Require `A.native_runtime_signing.status` to match `runtime_signing`. Open `A.native_runtime_signing.dsse_envelope` with the unique
`keys.runtimes[]` public_key matching agent_id, org_id if supplied, and keyid.
Require exactly `schema_version:"osuite.native_runtime_call.v1"`, p's `org_id,agent_id,action_id` and m's three digest fields.
A mismatch breaks the executor-to-call link. If you lack the arguments, operation ID or mapping, report that hash as incomplete.

## 4. Resolve the policy in force
Find the unique `policies.json` records row with `revision=S.context_revision`.
Require `J(row.record) == row.revision`. Include the whole `osuite.policy-context-record.v1` object in stored array order.
Exclude the wrapper and `first_seen_at`. Match `record.policy_context_fingerprint` to S's same field.
Join `record.policies[]` to `content[]` by `(kind="policy",id,revision)`. For each unmasked item require `J(item.content) == item.revision`.
The hashed object holds `id,policy_type,rules,agent_ids`. Match ID and type. Read `content.rules` as stored JSON.
Likewise check `risk_templates[]` with kind `risk_template`. Check `builtin_controls` and a non-null `rule_rollout` with those names as the kind and a null ID.
`builtin_controls` holds workspace defaults for unsigned agents, low-trust agents, everyday commands and two-person approval. Sample: none of them changed a decision.
`workspace_profile` is withheld. Its revision stays in the record.
For `S.effective_rule_metadata` entries with `source="policy"` match `rule_id,policy_revision,rule_type` to the record's `id,revision,policy_type`.
Rules of type `require_approval` apply when `agent_ids` is null or lists the agent, and `rules.action_types` lists the action type. This guide does not define the other policy types, so report a match on one of them as incomplete.

Sample: the metadata IDs equal `S.matched_rules`, their count equals `S.effective_rule_count` and each `outcome_action` equals the route.
Positions 1–5 require review for resize and delete. At 6–7 the same rule ID covers delete alone. Resize at 6 matches no rule.
A digest mismatch means inconsistent history. Missing rows, null revisions and a needed revision in `missing` mean incomplete history.
A `content[]` row with `content_redacted:true` had sensitive values replaced. Its digest cannot be recomputed, so report that rule's text as incomplete. The row's `redacted_paths` lists sorted JSON Pointers (`~0` for `~`, `~1` for `/`).
Each replacement is `{redacted_sha256:X}`, where X is `H(UTF8(original))` for a string and `J(original)` for any other type.

## 5. Check the workspace decision
Check `B.runtime_receipts[0].decision` for admission. Expect `admitted` on automatic release and `review` on referral.
The `allow` route has empty `B.approvals` and `B.approval_receipts` and null `p.observation.approval_decision`.
For `require_approval` read the workspace receipt R in `B.approval_receipts`. The route `require_dual_approval` holds two receipts and is outside this guide. Match the array to `A.approval_context.receipts`.
Require `R.receipt_hash = J(R without receipt_hash)`. Keep all other fields, including `reason`. Apply the same rule to `A.cava.receipt`.
`B.approvals` repeats `actor_id,actor_type,source,decision,decided_at`, and `reviewer_role` when the receipt has one. For a vote in Studio the type is `human_approver` and the source is `workspace`.
Check `workflow_id="wf_"+A.action_id`, `policy_id=S.policy_version_id`, and `tool_input_digest=m.input_digest`.
Require `R.approval_binding="canonical_fingerprint"`. Match R and `R.approval_scope` on action_id and canonical_fingerprint. Require `kind="single_action"` and `reusable=false` in scope.
Use A's action ID and `A.cava.fingerprint`, which is `J(A.cava.canonical_action without raw_operation)`.
For `A.cava.ir.semantic_key` and `A.cava.verification.semantic_key`, take `J` of the object containing just
`actor,operation,resource,effect,authority_boundary,data_boundary,approval_binding` from that ir.
`B.risk_result.governance_signals.semantic_key` is a different value despite its name. Sample: it equals m's input hash.
Match `R.decision` to `p.observation.approval_decision`. Expect `R.workflow_state` to be `approved` for `allow` and `denied` for `deny`.
Expect `B.approval_summary.approval_state` to be `satisfied`, `denied` or `not_required` for approval, denial or automatic release respectively.
A bad receipt hash or scope leaves the vote unbound. It has no separate reviewer signature.

Sample: `R.approval_fingerprint` is `"apfp_"+H(compact UTF-8 JSON of seed)`. Keep this top-level order. Sort `A.target_systems` by UTF-16 code units, like object keys.
```text
{v:2,agent_id:A.agent_id,runtime_session_id:A.runtime_session_id,action_type:A.action_type,
 declared_goal:A.declared_goal,authorization_scope:null,systems_touched:sorted(A.target_systems),
 cava_fingerprint:A.cava.fingerprint,tool_input_digest:m.input_digest,authorization_context:X}
```
X is an object nested in the seed. Write its members in canonical order. It is `{execution_boundary:{terminal_action_available:false},policy_context_fingerprint:S.policy_context_fingerprint,policy_snapshot:Y,route_decision:B.route_decision}`.
Y copies S without `context_revision,policy_context_fingerprint`. Sort each of `matched_rules,effective_rule_metadata,decision_reason_codes,required_actors,required_checks` by the UTF-16 code units of each item's canonical JSON text.

For `deny` require `B.proof_kind="non_execution_proof"` and `B.outcome.non_execution` with `source="approver"`.
Match its `decision,actor_id,action_id,reason,decided_at` to R. Match `input_digest` to m and `input_digest_kind` to `tool_input`.
For a reviewer's denial `rule_ids=[]` and `guard_decision_id=null`. Observation, execution and outcome have status `failed` and end at `decided_at`.
To check `B.outcome.non_execution.previous_proof_digest`, copy M. Empty `approvals` and `approval_receipts`. Set `actionEnvelope` to a copy of K's action envelope plus `tool_input_digest=m.input_digest`.
Replace `execution` with `{status:"pending_approval",decision:"require_approval"}` and `outcome` with `{status:"pending_approval"}`. Compare `D` of this copy.
Denial stops dispatch. Require no owner receipt or closure. Record a workspace denial. The records hold no target result for it, so look in the target's own log. Sample: `audit.json` lists no change for this call.

## 6. Check the target finding for dispatched calls
In `B.outcome` take `native_owner_receipt={claims:Q,signature}` and `native_owner_closure=Lc`.
Q has exactly `schema_version,org_id,action_id,resource_id,key_id,input_digest,receipt_id,complete,final,observed_at,outcome,resource_reference,previous_proof_digest,observation_digest`. Match `schema_version` and `A.native_resource.receipt_schema` to `osuite.native_owner_receipt.v2`.
Match `org_id,action_id` to p and `resource_id,key_id,input_digest` to A's native_resource.
Require safe `resource_id` and `receipt_id`, `complete=true` and `final=true`.
Choose one `keys.owners[]` by resource_id and SPKI hash of public_key equal to key_id. If present, `evidence_class` on p or any pin for that key must be `resource_signed`.
Verify the decoded Base64 Ed25519 signature on `UTF8(Q.schema_version) || 0x0a || C(Q)`, with no DSSE header or final newline.
Lc must equal `{schema_version:"osuite.native_owner_closure.v1",source:"resource_owner",closed_by:{resource_id:Q.resource_id},authentication:{method:"ed25519",key_id:Q.key_id},previous_proof_digest:Q.previous_proof_digest,original:p.observation}`.
Require `Q.observation_digest=J(Lc.original)`. Use exactly `status,timestamp_start,timestamp_end,error_message,route_decision,approval_decision`.
Use UTC milliseconds. Start is required. End and error text may be null. Require status `running`, `completed` or `failed` and approval `allow` or null.
Match the route to B and status and end time to execution and outcome. Require timestamp_start ≤ observed_at ≤ verification time plus 30 seconds.
Apply any owner pin bounds as `valid_from <= observed_at < valid_until`. Compare instants in UTC.
Recompute `Q.previous_proof_digest` as `D(M)` after deleting just the two owner fields from M.outcome.
On mismatch, if `M.outcome.resource_confirmation.source="workspace_reviewer"`, also remove `resource_confirmation` and retry.
`committed` means the target reports the change took effect. Require `resource_reference` matching `[A-Za-z0-9_:/.-]{1,240}`.
`absent` means the target reports no such effect. Require `resource_reference=null`. Missing or invalid evidence gives `unknown`.

## Sample results
The witnessed range 1–7 in `run/` has head `92bb509b4e3db0fb9d55b84b9520e4eda7b224c4e89fe6c3869301642e23c106`.
Positions 1, 3 and 7 were approved and committed. Both interrupted calls were approved and reported `failed`.
At 4 the change committed. At 5 it was absent. At 6 it committed on automatic release. At 2 the reviewer denied the call.
That gives five committed, one absent and one denied call with no target finding. `audit.json` shows no change for the denied call.
The range check in SDK 3.0.0 needs a target finding at every position. It reports `OWNER_CLOSURE_MISSING` at 2 and `RECORD_VERIFICATION_FAILED` overall, although the signatures, order and count match.

## What the format cannot prove
The range is tamper-evident relative to trusted keys and scope. It cannot detect an unlogged call or a direct target change.
It cannot establish key ownership, who used an account, clock accuracy, or whether a signer told the truth.
A signed policy snapshot cannot establish correct enforcement or reveal withheld text. A vote cannot establish execution.
A target finding is scoped to the call and observation. It says nothing about later changes.
