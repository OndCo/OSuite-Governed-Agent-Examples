# Contributing

This repository welcomes small, reviewable contributions that make action-bound governance easier to understand across agent frameworks.

Good contributions:

- improve an example without adding product-specific dependencies;
- add a new runtime adapter example with a clear action envelope;
- tighten JSON schemas or documentation;
- add tests for envelope, lease, outcome, or proof behavior;
- improve PR packets for standards or framework repositories.

Please avoid:

- adding OSuite SaaS internals;
- introducing a large framework dependency when a small example is enough;
- turning examples into sales material;
- hardcoding real customer data, secrets, API keys, or production URLs.

## Development

```bash
npm test
npm run examples:smoke
```

All examples should remain runnable with local mock governance unless a README explicitly marks the example as optional.
