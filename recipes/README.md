# Recipes

Reviewed attach recipes for well-known apps (task USE-4, decision D76). Each file names one app: the images it
matches (a repository, without a registry or a tag), how the adapter reads its output (`log`: web access lines,
the app's own request line forms, its sign-in lines), its health URL, the standard rules its events feed, its own
reviewed rules (without IDs: the draft gives them) and the targets to protect.

| Recipe | Images | Reads | Its own rules | Protected |
| --- | --- | --- | --- | --- |
| `nginx` | `nginx`, `nginxinc/nginx-unprivileged` | Access lines | Requests for files a site never serves | Loopback |
| `httpd` | `httpd` | Access lines | The same | Loopback |
| `gitea` | `gitea/gitea` | Failed sign-in lines; router lines | None: S1 and S3 read its sign-ins | Loopback; `admin`, `gitea_admin` |
| `keycloak` | `keycloak/keycloak` | Its event logger's `LOGIN_ERROR` lines | None: S1 and S3 read its sign-ins | Loopback; `admin` |
| `wordpress` | `wordpress` | Access lines | Repeated sign-in posts; requests for files a site never serves | Loopback; `admin` |

A recipe only suggests what attach would otherwise ask: a Compose label wins, then a person's answers, then a recipe,
then attach's guess from the service's own lines. It adds no action, no automatic action and no pin, and offers no
admin call. Attach uses one only for a service whose image it matches, and not when its format reads none of the
service's last lines (threat-model T43). [Attach a system](../docs/guides/attach.md#recipes-for-well-known-apps)
says more.

Each file's SHA-256 is pinned in `bounded_agent/recipes.py` (`PINNED`); a recipe whose bytes changed is not used.
After a reviewed edit, update its digest there in the same commit: `tests/program/test_recipes.py` recomputes each
one, and tests each recipe on synthetic sample lines.
