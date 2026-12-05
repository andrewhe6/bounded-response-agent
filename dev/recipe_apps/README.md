# Recipe apps

Two well-known apps, each a Compose project with no data of its own and its port on loopback only, for USE-4's
live check of the recipes ([recipes/](../../recipes/README.md)): `nginx/` (the nginx recipe) and `gitea/` (the
gitea recipe). Start one with `docker compose up -d` in its folder, then attach it with `bounded-agent attach
recipe-nginx` (or `recipe-gitea`): attach names the recipe it uses. `docker compose down` in the folder removes it;
`bounded-agent detach <system>` removes what attach wrote.

What the live check sent, from this computer only: requests for files a site never serves to nginx (`curl
http://127.0.0.1:8810/.env`, `/.git/config`, `/.aws/credentials`), and failed sign-ins to Gitea as users that don't
exist. The record is in [USE-everyday.md](../../docs/releases/USE-everyday.md).
