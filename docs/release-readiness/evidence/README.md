# Product release evidence

The readiness checker tracks P01–P20, 64 registered features and I1–I18.
Task directories include local and synthetic verification records. Their
presence alone cannot close a release item. The current `readiness.json`
registers no reviewed completion evidence, so every item remains open.

Store reviewed release artifacts and acceptance logs under the producing task.
Register their provenance in `readiness.json`. The task ledger supplies merge
status and evidence references. Keep checker regression logs in `tools/evidence/`.

See [the checker contract](../../../tools/release_readiness/README.md) for
formats, commands and limits. The owner makes the release decision.
