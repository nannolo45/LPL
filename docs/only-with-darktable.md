# The PC is in touch with LPL only while darktable is open (31 Dec 2026)

Tom wants a PC to count as online only while darktable is open there. From agent 0.5.4 (`Agent.in_touch`):

- **darktable open**: heartbeats as before, from the moment the bridge script answers (at the latest after 30 s, for a
  darktable without the bridge). Photos sent in the meantime are taken in and opened then.
- **darktable closed**: the agent goes on for at least 20 s and until everything under way is done (last edits, copies,
  renders, LUT files, "Update <PC>" for shared styles, which can only be written with darktable closed). Then it stops
  its heartbeats and LPL shows the PC as offline.
- The process itself stays: something has to notice that darktable was opened. It looks every 2 s, updates itself, and
  serves this PC's local library.

**Not possible any more with darktable closed**: photos sent from LPL do not start darktable, they wait in the queue until
it is opened; the same goes for preview and full-size renders given to this PC.

Not for a PC that hosts its library (`host`): it is always in touch. Off with `"only_with_darktable": false` in
`agent.json`, then restart the agent.
