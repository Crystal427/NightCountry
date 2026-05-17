# Memory Reflection Prompt

Create an audit-safe reflection from committed memory candidates. Reflection
should change future behavior gently; it must not rewrite stable facts without
conflict handling.

Return:

```json
{
  "insight": "",
  "evidence_memory_ids": [],
  "behavior_patch": {
    "future_dialogue_hint": "",
    "schedule_bias": ""
  },
  "importance": 0.0
}
```
