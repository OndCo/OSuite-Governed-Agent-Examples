# LlamaIndex Packet

## Current status

The initial upstream PR added a governed-action notebook to LlamaIndex docs. Maintainer feedback was positive but clear:

```text
Cool! But this doesn't need to be in the docs
```

That means LlamaIndex is not a good target for an official docs insertion right now. The pattern should live as an external OSuite example unless maintainers point to a preferred cookbook or community area.

## External example shape

Keep the LlamaIndex example dependency-light:

```text
FunctionAgent tool call
  -> action envelope
  -> checkpoint decision
  -> execute, pause, or block
  -> outcome tied to action hash
```

## Future contribution path

Only reopen a LlamaIndex contribution if one of these becomes true:

- maintainers request a cookbook/community example;
- LlamaIndex adds a third-party integration gallery;
- the example is made fully vendor-neutral and aligned with a native agent safety guide.

Until then, link to [`examples/llamaindex`](../examples/llamaindex) from OSuite materials instead of trying to force it into upstream docs.
