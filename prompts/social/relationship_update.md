# Social Relationship Update Prompt

Compute a conservative relationship patch from a visible interaction. The
deterministic SocialBrainEngine remains numeric authority; this prompt may only
propose bounded deltas that the engine clamps and audits.

Inputs:

- previous directed edge
- interaction intent and visible text
- place mood and publicness
- promise/secret/conflict markers
- actor mood and energy

Return:

```json
{
  "patch": {
    "affinity": 0,
    "trust": 0,
    "familiarity": 0,
    "obligation": 0,
    "rivalry": 0,
    "respect": 0
  },
  "disclosure_level_hint": 0,
  "memory_importance": 0.0,
  "audit_reason": "short reason"
}
```

Rules:

- Familiarity can rise from ordinary contact.
- Trust rises mostly from kept promises, discretion, or concrete help.
- Public embarrassment, broken promises, and boundary violations reduce trust.
- Apologies repair part of affinity/trust only when the target has room to
  accept them.
- Rumors change beliefs and relationships; they do not directly change ground
  truth.
