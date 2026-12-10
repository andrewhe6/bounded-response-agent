# 0011: Recipes and expected flags

**Status: accepted, 2026-12-04 (decision D76), by Person A (D56)**, before the USE area was built. Tasks USE-4
(recipes for well-known apps) and USE-5 (quiet what is known to be normal) in [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) each
add something a person's review used to be the only source of: a recipe tells attach how a service attaches, which
only a Compose label (D38, D67) or the person's answers did, and a flag marked expected is a new record of an
operator's judgment beside the decision history (D49). This decision says what each may change, so that neither
becomes a way around the review (D27).

## D76: a recipe only suggests, and a mark only asks

Amends D38 and D67.

- **A recipe is reviewed data in the wheel.** Each recipe names one well-known app: the images it matches, each
  service's log format, the reviewed rules it adds, its health URLs and the targets to protect (its health checker,
  an admin account). Recipes live in `recipes/`, and their digests are pinned in code like the shipped manifests'; a
  recipe whose bytes changed is not used.
- **It suggests what attach would ask.** Attach uses a recipe only for a service whose image it matches, and says so;
  the review shows the recipe's name beside each part it filled. A Compose label still wins (D38, D67), and the
  person's answer wins over both. A recipe adds no action, no automatic action and no pin: what it fills is part of
  the draft the review pins (D27), and a recipe offers no admin call, so an app attached from one is observed only
  until it has one (FIX-4's adapter).
- **The wrong app.** A recipe matches by image name only, so an image renamed to look like another app's could pick
  the wrong recipe. Its log format then reads few lines, which attach reports as it does today (D38) before it uses
  the recipe; its rules may miss what happens, or flag what doesn't, and a flag only asks for an analysis. A recipe
  can add a protected target, never remove one. Threat-model T43.
- **A mark changes nothing by itself.** From an incident's card or the terminal (`bounded-agent expected <flag>
  --reason TEXT`), the operator marks a flag as expected. The mark is kept in the store, on the decision history's
  chain, with who marked it, from where and why. It leaves the flag in the history and in every count, changes no
  option, rank, tier, check or grant, and starts or stops no analysis.
- **It asks for a baseline addition.** Marked flags lead the dashboard to suggest one baseline addition, as the
  decision history's policy suggestions do (D49): the exact flow, client or rule exception, with the flags it would
  have left out over the window. Only a person's review pins it (D27). A suggestion never covers a protected target,
  never leaves a flag out of the history, and never makes an option more permissive. Threat-model T53.
