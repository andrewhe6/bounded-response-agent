# Skills

The reviewed instructions the Mapper, Investigation and Response agents read beyond a system's own (decision
D66). Each skill is a folder with one `SKILL.md`: a header that names it and says what it is for, then the text a
model reads. A paragraph's lines are joined as Markdown joins them, so the files stay wrapped for people.

- **`index.json` lists every skill** in the order a call reads them, with the agents that read it, when (`always`,
  or only on a follow-up, a re-think, with precedents or with techniques), and the file's SHA-256.
  `product/skills.py` pins the index's own SHA-256.
- **Trusted code picks a call's skills** from what its input holds. A model is never offered a tool to read one,
  and a call makes no extra model call for them. The trace names each skill and its digest.
- **A playbook is a skill for a family of ATT&CK tactics** (`playbook-*`), with a part for the Investigation
  agent and one for the Response agent (`### For the ... agent`): what to weigh, never what to pick. Trusted code
  picks at most three a call, from the tactics of the techniques the reviewed rules tagged, never from a model's
  hypothesis. Every vetted tactic has exactly one.
- **A skill is guidance, never authority.** What it says changes no option, rank, tier, check or grant; every check
  after a reply stays.
- **A broken skill calls no model.** A file that is missing, changed or malformed makes every skill unavailable, and
  the analysis stops as it does when the model can't be reached: flags kept, nothing proposed.
- **Skills name no system.** A system's own wording stays in its manifest's instructions. No skill names a
  scenario, a lab's accounts or addresses, or an expected answer; a test checks.

To change one: edit the file, read the diff, then run `.venv\Scripts\python.exe dev\skills.py --write`, which
writes each file's SHA-256 into the index and pins the index's in `product/skills.py`, and commit them together.
`dev/skills.py` alone checks them. [What the model sees](../docs/reference/model-inputs.md) lists each agent's
skills.
