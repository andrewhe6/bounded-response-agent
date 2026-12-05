"""USE-4 (D76): reviewed recipes for well-known apps, each tested on synthetic sample lines; attach uses one for a
service whose image it matches, below a Compose label and the person's answers, and never one that reads none of the
service's lines (T43); the draft gets its rules and protected targets, and the review says so."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from bounded_agent import adapter, compose, locate, recipes
from bounded_agent.ask import Asker
from product import paths
from product.detection.rules import RulePack
from attach_docker import FakeDocker, port
from attach_docker import home  # noqa: F401 - a fixture

APPS = ("gitea", "httpd", "keycloak", "nginx", "wordpress")
WHEN = "04/Dec/2026:10:00:00 +0000"


def test_every_recipe_is_pinned_by_its_digest_and_a_changed_one_isnt_used(monkeypatch, tmp_path):
    folder = paths.shipped("recipes")
    assert sorted(path.stem for path in folder.glob("*.json")) == sorted(recipes.PINNED) == list(APPS)
    for name in APPS:
        assert recipes.PINNED[name] == hashlib.sha256((folder / f"{name}.json").read_bytes()).hexdigest(), \
            f"{name}: update its digest in bounded_agent/recipes.py after a reviewed edit"
    found, problems = recipes.available()
    assert sorted(found) == list(APPS) and problems == []
    copy = tmp_path / "recipes"
    copy.mkdir()
    for path in folder.glob("*.json"):
        (copy / path.name).write_bytes(path.read_bytes())
    (copy / "nginx.json").write_bytes((folder / "nginx.json").read_bytes().replace(b"127.0.0.1", b"10.0.0.1"))
    monkeypatch.setattr(recipes, "FOLDER", copy)
    found, problems = recipes.available()
    assert "nginx" not in found and problems == ["The nginx recipe changed since it was reviewed, so it isn't used."]


def test_an_image_is_matched_by_its_repository():
    assert recipes.repository("docker.io/library/nginx:1.27-alpine") == "nginx"
    assert recipes.repository("quay.io/keycloak/keycloak:26.0@sha256:0123") == "keycloak/keycloak"
    assert recipes.repository("localhost:5000/gitea/gitea:1.22") == "gitea/gitea"
    assert recipes.match("wordpress:6-apache").name == "wordpress" and recipes.match("httpd:2.4").name == "httpd"
    assert recipes.match("mynginx:1") is None and recipes.match("") is None and recipes.match("evil/nginx") is None


@pytest.mark.parametrize("bad", [{"recipe_version": 2}, {"images": ["docker.io/nginx:1"]}, {"log": {"tail": "x"}},
                                 {"health": {"port": 0, "path": "/"}}, {"standard": ["no_such_rule"]},
                                 {"rules": [{"id": "R1"}]}, {"protected": {"client": []}}, {"extra": 1}])
def test_a_malformed_recipe_is_refused(bad):
    data = {**json.loads((paths.shipped("recipes") / "nginx.json").read_text(encoding="utf-8")), **bad}
    with pytest.raises(ValueError):
        recipes.validate(data)


SAMPLES = {
    "nginx": ([f'172.18.0.1 - - [{WHEN}] "GET / HTTP/1.1" 200 615 "-" "Mozilla/5.0"',
               f'172.18.0.1 - - [{WHEN}] "GET /admin?token=abc123 HTTP/1.1" 403 153 "-" "curl/8"'],
              [f'203.0.113.9 - - [{WHEN}] "GET {path} HTTP/1.1" 404 153 "-" "scanner"'
               for path in ("/.env", "/.git/config", "/.aws/credentials")]),
    "httpd": ([f'172.18.0.1 - - [{WHEN}] "GET / HTTP/1.1" 200 45'],
              [f'203.0.113.9 - - [{WHEN}] "GET {path} HTTP/1.1" 404 196' for path in ("/.env", "/.htpasswd", "/.git/HEAD")]),
    "gitea": (["2026/12/04 10:00:01 ...eb/routing/logger.go:102:func1() [I] router: completed GET /explore/repos for "
               "172.18.0.1:53210, 200 OK in 12.3ms @ explore/repo.go:166(explore.Repos)"],
              [f"2026/12/04 10:00:0{n} ...rs/web/auth/auth.go:220:SignInPost() [I] Failed authentication attempt for "
               f"mallory from 203.0.113.9:5321{n}: user does not exist [uid: 0, name: mallory]" for n in range(5)]),
    "keycloak": (["2026-12-04 10:00:00,100 INFO  [io.quarkus] (main) Keycloak 26.0.0 on JVM started in 9.1s"],
                 ['2026-12-04 10:00:00,123 WARN  [org.keycloak.events] (executor-thread-1) type="LOGIN_ERROR", '
                  'realmId="0b5c", realmName="master", clientId="security-admin-console", userId="null", '
                  f'ipAddress="203.0.113.9", error="user_not_found", username="user{n}"' for n in range(2)]
                 + [f"WARN [org.keycloak.events] type=LOGIN_ERROR, realmId=master, clientId=account, userId=null, "
                    f"ipAddress=203.0.113.9, error=invalid_user_credentials, username=user{n}" for n in range(2, 5)]),
    "wordpress": ([f'172.18.0.1 - - [{WHEN}] "GET /license.txt HTTP/1.1" 200 19915 "-" "curl/8"',
                   f'172.18.0.1 - - [{WHEN}] "GET /?p=1 HTTP/1.1" 200 5120 "-" "Mozilla/5.0"'],
                  [f'203.0.113.9 - - [{WHEN}] "POST /wp-login.php HTTP/1.1" 200 4321 "-" "python-requests/2"'] * 5),
}
# What the attack lines are flagged as: the recipe's own rule, or a standard one its events feed.
FLAGGED = {"nginx": "W1", "httpd": "W1", "gitea": "S1", "keycloak": "S1", "wordpress": "W1"}


@pytest.mark.parametrize("name", APPS)
def test_each_recipe_reads_its_apps_lines_and_its_rules_flag_the_attack(name, tmp_path):
    recipe = recipes.load(name)
    normal, attack = SAMPLES[name]
    read, total = recipes.reads(recipe, normal + attack)
    assert total == len(normal) + len(attack) and read >= len(attack)
    log = recipes.log_for(recipe, "web", skip=[recipe.health["path"]])
    module = adapter.template_module()
    config = {"system": "app", "event_prefix": "app", "business": {"unit": "requests"},
              "mission": {"requirement": "It serves.", "service": "web"}, "health": [{"service": "web", "url": recipe.health_url("web")}],
              "logs": [log], "counters": [], "functions": [], "actions": [], "probes": [], "listen": {"read": 8790, "control": 8791,
              "gelf": 12201, "names": ["agent-adapter"]}, "secrets": {"read_token": "/r", "control_token": "/c"},
              "state_dir": str(tmp_path / "state")}
    app = module.Adapter(config, call=lambda **_: (200, None), secret=lambda path: f"stand-in-{Path(path).name}-0123456789")
    recorded = sum(app._line(log, line.encode()) for line in normal + attack)
    events = list(app.contract._events)
    assert recorded == len(events) >= len(attack) - (1 if name == "wordpress" else 0)
    assert "abc123" not in json.dumps(events)  # a query string never reaches Bounded Response
    manifest = {"system": "web", "rules": [], "labels": {"rules": {}}}
    reference = {"response_policies": [{"id": "POL"}]}
    lines = recipes.draft_parts(manifest, reference, {"web": name})
    assert lines[0].startswith(f"web: recipe {name}")
    pack = RulePack(manifest["rules"], {}, lambda event: {}, ())
    flags = [found[0] for found in (pack.classify(event, None) for event in events) if found and found[1] == "alert"]
    assert FLAGGED[name] in flags, (name, flags)
    quiet = [pack.classify(event, None) for event in events[:len(normal)]]
    assert not [found for found in quiet if found and found[1] == "alert"]
    assert set(recipe.protected) <= set(reference["response_policies"][0]["limits"]["protected"])


def offer(home, monkeypatch, *, image="nginx:1.27", logs=None, labels=None, more=None):
    lines = logs if logs is not None else [f'172.18.0.1 - - [{WHEN}] "GET / HTTP/1.1" 200 615 "-" "curl/8"'] * 6
    docker = FakeDocker(home / "project", {"web": [port(8080, 80)]}, labels=labels, logs={"web": lines},
                        images={"web": image}, name="shop")
    found = locate.resolve("shop", Asker(interactive=False), runner=docker)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    monkeypatch.setattr(compose.docker_local, "refusal", lambda runner: None)
    said: list[str] = []
    given = {"adapter": True, "actions": [], **(more or {})}
    record = adapter.offer(found, Asker(given, interactive=False), said.append, name=None, container=False,
                           labeled={"web": labels["web"]["bounded-response.attach"].split(":")[1]} if labels else None,
                           runner=docker)
    return record, said


def test_attach_uses_the_recipe_its_image_matches_and_says_so(home, monkeypatch):
    record, said = offer(home, monkeypatch)
    assert record.recipes == {"web": "nginx"}
    assert any("the nginx recipe, for its image nginx:1.27 (6 of 6 lines read as its format)" in line for line in said)
    assert any("reads: web (the nginx recipe)" in line for line in said)
    config = json.loads((record.folder / "adapter" / "adapter.json").read_text(encoding="utf-8"))
    # the service's own health check names its URL, so the recipe's isn't needed
    assert config["health"] == [{"service": "web", "url": "http://web:8000/health"}]
    assert config["actions"] == []  # a recipe offers no admin call: observed only (FIX-4)
    assert {rule["event_type"] for rule in config["logs"][0]["map"].values()} == {"http_request"}


def test_a_label_or_an_answer_wins_over_a_recipe(home, monkeypatch):
    labeled, _ = offer(home, monkeypatch, labels={"web": {"bounded-response.attach": "logs:json"}},
                       more={"json_kind_field_web": "event", "json_kinds_web": "login", "json_outcome_field_web": "ok",
                             "json_detail_web": "user,ip", "json_login_user_web": "user", "json_login_address_web": "ip",
                             "health": [{"service": "web", "url": "http://web:80/"}]})
    assert labeled.recipes == {}
    answered, said = offer(home, monkeypatch, more={"system": "shop2", "log_format_web": "access"})
    assert answered.recipes == {} and not any("recipe" in line for line in said)


def test_a_recipe_that_reads_none_of_the_lines_isnt_used(home, monkeypatch):
    lines = [json.dumps({"event": "login", "user": "bo", "ok": True})] * 6
    record, said = offer(home, monkeypatch, logs=lines, more={"json_kinds_web": "login", "json_outcome_field_web": "ok",
                                                              "json_detail_web": "user,ip", "json_login_user_web": "user",
                                                              "json_login_address_web": "ip", "health": [
                                                                  {"service": "web", "url": "http://web:80/"}]})
    assert record.recipes == {}
    assert any("matches the nginx recipe, but the recipe reads none of its 6 lines, so it isn't used" in line
               for line in said)


def test_the_recipes_ship_in_the_wheel():
    text = Path(paths.ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"recipes*"' in text and 'recipes = ["*.json", "*.md"]' in text


def test_the_draft_gets_the_recipes_rules_and_protected_targets(home, monkeypatch):
    from bounded_agent import attach, draft, systems
    from integrations.contract.manifest import validate

    notes = paths.ROOT / "tests" / "fixtures" / "manifests" / "notes"
    fixture = (json.loads((notes / "manifest.json").read_text(encoding="utf-8")),
               json.loads((notes / "reference.json").read_text(encoding="utf-8")))
    monkeypatch.setattr(draft, "draft", lambda client, **options: (json.loads(json.dumps(fixture[0])),
                                                                     json.loads(json.dumps(fixture[1]))))
    monkeypatch.setattr(draft, "write", lambda folder, manifest, reference, *rest: written.update(
        manifest=manifest, reference=reference))
    written: dict = {}
    record = systems.Attached(system="notes", kind="compose", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8791", manifest="local", recipes={"web": "wordpress"})
    said: list[str] = []
    assert attach.manifest_step(record, said.append, client=object()) == "drafted"
    assert any(line.startswith("Recipe for web: recipe wordpress (WordPress): its log format and health URL, rules N")
               for line in said)
    manifest, reference = written["manifest"], written["reference"]
    validate(manifest)
    added = [rule for rule in manifest["rules"] if rule.get("title") == "repeated sign-in attempts at WordPress"]
    assert len(added) == 1 and added[0]["id"].startswith("N")
    assert "admin" in reference["response_policies"][0]["limits"]["protected"]["account"]
