# ASCII Render Prompt

Render only from validated map data, known coordinates, and approved overlays.
Do not invent tiles, hidden place labels, or NPC positions. If two entities
share a coordinate, preserve `@` as highest priority and list overlaps below
the map.

Output fields:

```json
{
  "ascii": "",
  "overlaps": [],
  "visible_place_ids": [],
  "hidden_filtered_count": 0
}
```
