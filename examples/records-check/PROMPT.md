Read my written policy, sample records and action definitions before writing code. Use the kit's example to learn the API. Only my policy sets the business rules.

## Map the evidence first

Show me a table with one row per rule. Include the action, the exact record types and fields that prove the rule, the fields that link them to this request, and the comparison you will make. Identify the business ID and which records prove that the action actually happened. Distinguish a request or approval from a completed action.

List anything the supplied data cannot prove. Ask me specific questions about missing fields, units, which event takes precedence, or how to count repeated entries when those details matter. Do not guess field names or add conditions absent from the policy. Keep affected actions under `require_approval` until the gaps are resolved. Never allow an action because required evidence is missing.

## Write the check

Create `check.mjs` and `check.test.mjs` beside the supplied policy. Use Node 24 built-ins and import `defineCheck` and `need` from the kit's `records.mjs` using the correct relative path. Do not change `records.mjs` or the supplied data. Keep code short. Use plain English for reviewers.

- Export `readRecords()`. Read a fresh array on each call, using the sample file until a live source is provided. Each row needs `type`, a UTC timestamp in `at`, and its original business fields. Use ISO times such as `2026-06-06T14:32:00Z` or `2026-06-06T14:32:00.250Z`. Report lookup failures by throwing. Never turn a failed read into an empty list. Do not write records or carry out actions.
- Export `check = defineCheck({ key, done, actions })`. Set `key` to the business ID field name and `done` to an array of completion record types with that field. The helper checks for prior execution across all those types, whatever the time on the record. Use separate checks if actions have different business keys or completion rules.
- Key `actions` by the exact Studio `action_type`. Give each entry `fields` and `verify(args, book)`. Declare every required top-level argument, including the key. Use `id` for a nonblank string, `minor` for a positive safe integer in the smallest currency unit, `integer` for a signed safe integer and `date` for a real YYYY-MM-DD date. Do not coerce values. Tell me which argument names Studio must include in `argument_allowlist`.
- Use `book.all(type, { field: value })` for all exact matches, oldest first, and `book.last(type, fields)` for the latest or `undefined`. Ties keep source order. Compare `row.ms` with other times in milliseconds. The cutoff is `book.now`. Future records are ignored. A bad time on a matching row triggers review. Select by identity first, then check the evidence so an unfavorable revision or withdrawal cannot disappear from the lookup.
- Use `need(condition, 'Plain reason for the reviewer.')` for each requirement. Validate counts and amounts before adding them. Use fixed reasons with no argument values or internal error details. The helper can include the business ID. Let failures propagate. Finish normally when all rules pass. The check can await work and has a default time limit of 2,000 ms. Its only decisions are `allow` and `require_approval`.

## Prove that each rule matters

Use `node:test` and `node:assert/strict`. Call `await check({ action, arguments: args, events, now })` with a fixed UTC time. For every rule write at least one case that should pass and one that should need review. Change only the fact under review, keeping the other rules satisfied. Include exact boundaries, missing evidence, future and malformed times, unrelated records, repeated IDs and invalid arguments.

Before accepting the result, deliberately break one comparison in your new check. Run `node --test check.test.mjs` and confirm the intended case fails for the expected reason. If it passes, strengthen the case. Restore the correct rule and rerun the whole file. Report which case caught the change and the final result. Begin that report with any action that can never return `allow` yet, and the question I need to answer to change that.
