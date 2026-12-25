# Bound automatic voice final understanding

Status: implemented, with synthetic speech qualification.

Automatic endpointing is not evidence of semantic completion. The final audio check uses a compact versioned interpretation instead of the full schema and operational context. It sees a few recent published messages and returns a turn shape, speech act, and ordered objectives. A recognized correction keeps the last objective; two independent questions remain separate. A narrow validation rule catches a comparison that ends before its second argument.

The controller distinguishes three non-commit outcomes: unfinished speech stays open, a finished question with no referent asks for clarification, and a timed-out call re-arms for a fresh turn. None creates a durable task or triggers an automatic repeat. The underlying worker may still be finishing a cancelled request; server-side cancellation is not inferred. Manual upload and typed inference keep their existing contracts, and no raw audio is retained.

A shorter prompt improves this replay but does not make the local voice assistant real-time. Real microphone timing, broad correction accuracy and provider cancellation still require qualification.
