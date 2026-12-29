# ShopCare Agent project guidance

## Product direction

- Keep the product focused on a single, controllable customer-service agent.
- Do not introduce multiple agents unless the project owner explicitly changes this decision.
- Prefer completing a narrow business workflow end to end over adding more tools or agents.
- The first closed workflow is an ordinary return: application, review, return shipment,
  inspection, refund, and customer status queries.

## Engineering boundaries

- The LLM identifies intent and explains results. Business rules, amounts, permissions, and
  state transitions must be enforced in deterministic services and database transactions.
- Never accept order ownership or other authorization facts from model-generated arguments.
- LangGraph checkpoints hold conversational progress; business state belongs in business tables.
- Apply database changes through Alembic migrations. Demo reset scripts may rebuild SQLite, but
  production-shaped changes must include a migration and migration test.
- External OMS, logistics, and payment integrations enter through adapters. Do not import
  provider-specific SDK types into agent or domain code.
- High-impact actions require explicit customer or operator confirmation and an idempotency key.

See `docs/decisions/0001-single-agent-return-workflow.md` before changing product scope.
