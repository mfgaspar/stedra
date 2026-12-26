"""The container image and the Docker Compose deployment files."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from stedra.core.config import Config

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy" / "docker-compose"


def _yaml(name: str) -> dict[str, Any]:
    data = yaml.safe_load((DEPLOY / name).read_text())
    assert isinstance(data, dict)
    return data


def test_stedra_file_parses_and_names_services() -> None:
    services = _yaml("docker-compose.yml")["services"]
    assert set(services) == {"stedra", "dex"}


def test_stedra_ports_bound_to_loopback() -> None:
    """Dex's placeholder password and the shared token stay off the network."""
    dex = _yaml("docker-compose.yml")["services"]["dex"]
    assert dex["ports"] == ["127.0.0.1:5556:5556", "127.0.0.1:8765:8765"]
    assert "ports" not in _yaml("docker-compose.yml")["services"]["stedra"]
    readme = (DEPLOY / "README.md").read_text()
    assert "127.0.0.1" in readme and "reverse proxy" in readme


def test_stedra_readme_adds_the_repo_before_using_it() -> None:
    readme = (DEPLOY / "README.md").read_text()
    added = readme.index('"name": "shop"')
    assert added < readme.index("/repos/shop/")
    assert readme.index("export API=") < readme.index("$API")


def test_dex_config_has_both_clients() -> None:
    clients = {c["id"]: c for c in _yaml("dex.yml")["staticClients"]}
    assert set(clients) == {"stedra-desktop", "stedra-web"}
    assert clients["stedra-desktop"]["public"] is True
    assert "http://localhost:5173/callback" in clients["stedra-web"]["redirectURIs"]


DESKTOP_CALLBACK = "http://127.0.0.1:53682/callback"


def test_desktop_client_registers_the_fixed_callback() -> None:
    """Dex matches redirect URIs exactly (checked against a live Dex v2.41.1): a bare
    http://127.0.0.1 does not admit other ports, so the desktop app's callback is fixed."""
    stedra_clients = {c["id"]: c for c in _yaml("dex.yml")["staticClients"]}
    configmap = yaml.safe_load((ROOT / "deploy" / "kubernetes" / "dex-configmap.yaml").read_text())
    k8s_dex = yaml.safe_load(configmap["data"]["config.yml"])
    k8s_clients = {c["id"]: c for c in k8s_dex["staticClients"]}
    for clients in (stedra_clients, k8s_clients):
        assert DESKTOP_CALLBACK in clients["stedra-desktop"]["redirectURIs"]
    assert DESKTOP_CALLBACK in (ROOT / "deploy" / "helm" / "stedra" / "values.yaml").read_text()


def test_stedra_env_file_is_git_ignored() -> None:
    assert "deploy/docker-compose/.env" in (ROOT / ".gitignore").read_text().splitlines()


def test_stedra_config_loads() -> None:
    config = Config.model_validate(_yaml("stedra-config.yml"))
    assert config.auth.issuer == _yaml("dex.yml")["issuer"]
    assert set(config.auth.client_ids) == {"stedra-desktop", "stedra-web"}
    assert config.auth.admin_groups == ["stedra-admins"]
    assert config.server.cors_origins


def test_dockerfile_runs_as_non_root() -> None:
    text = (ROOT / "Dockerfile").read_text()
    assert re.search(r"^USER stedra$", text, re.MULTILINE)
    assert "10001" in text


def test_the_image_starts_an_executable_the_package_installs() -> None:
    (command,) = re.findall(r"^CMD (\[.*\])$", (ROOT / "Dockerfile").read_text(), re.MULTILINE)
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    assert json.loads(command)[0] in scripts


def test_env_example_has_no_real_secrets() -> None:
    values = []
    for line in (DEPLOY / ".env.example").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            values.append((name, value))
    assert values
    assert all(value in ("", "change-me") for _, value in values)
    # any non-empty token would be a publicly known Admin bearer token
    assert dict(values)["STEDRA_API_TOKEN"] == ""


def test_stedra_service_requires_token_and_configures_git_credentials() -> None:
    env = _yaml("docker-compose.yml")["services"]["stedra"]["environment"]
    assert env["STEDRA_API_TOKEN"].startswith("${STEDRA_API_TOKEN:?")
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert env["GIT_CONFIG_KEY_0"] == "credential.https://github.com.helper"
    helper = env["GIT_CONFIG_VALUE_0"]
    assert "x-access-token" in helper and "$$GH_TOKEN" in helper
    assert "${" not in helper  # the token is read at run time, never interpolated into config


def test_dockerfile_uses_node_22() -> None:
    assert "setup_22.x" in (ROOT / "Dockerfile").read_text()


# --- Kubernetes manifests and the Helm chart -------------------------------------------

K8S = ROOT / "deploy" / "kubernetes"
HELM = ROOT / "deploy" / "helm" / "stedra"

K8S_FILES = [
    "namespace.yaml",
    "stedra-configmap.yaml",
    "stedra-secret.example.yaml",
    "stedra-pvc.yaml",
    "stedra-deployment.yaml",
    "stedra-service.yaml",
    "ingress.yaml",
    "dex-configmap.yaml",
    "dex-deployment.yaml",
    "dex-service.yaml",
    "kustomization.yaml",
]


def _k8s_docs() -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for name in K8S_FILES:
        loaded = [d for d in yaml.safe_load_all((K8S / name).read_text()) if d]
        assert loaded, name
        docs.extend(loaded)
    return docs


def _deployment(name: str) -> dict[str, Any]:
    for doc in _k8s_docs():
        if doc.get("kind") == "Deployment" and doc["metadata"]["name"] == name:
            return doc
    raise AssertionError(name)


def test_k8s_manifests_parse() -> None:
    docs = _k8s_docs()
    assert {d["kind"] for d in docs} >= {
        "Namespace",
        "ConfigMap",
        "Secret",
        "PersistentVolumeClaim",
        "Deployment",
        "Service",
        "Ingress",
    }
    spec = _deployment("stedra")["spec"]
    assert spec["replicas"] == 1
    assert spec["strategy"] == {"type": "Recreate"}


def test_k8s_stedra_deployment_is_hardened_and_probed() -> None:
    pod = _deployment("stedra")["spec"]["template"]["spec"]
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["fsGroup"] == 10001
    container = pod["containers"][0]
    assert container["resources"]["requests"] and container["resources"]["limits"]
    for probe in ("livenessProbe", "readinessProbe"):
        assert container[probe]["httpGet"]["path"] == "/health"
    mounts = {m["mountPath"]: m for m in container["volumeMounts"]}
    assert mounts["/data"]
    assert mounts["/data/config.yml"]["subPath"] == "config.yml"


def test_k8s_stedra_deployment_env_matches_docker_compose() -> None:
    container = _deployment("stedra")["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e for e in container["env"]}
    token = env["STEDRA_API_TOKEN"]["valueFrom"]["secretKeyRef"]
    assert not token.get("optional")
    assert "value" not in env["STEDRA_API_TOKEN"]
    assert env["GIT_CONFIG_KEY_0"]["value"] == "credential.https://github.com.helper"
    helper = env["GIT_CONFIG_VALUE_0"]["value"]
    # Kubernetes expands only $(VAR); a bare $GH_TOKEN reaches git untouched
    assert "x-access-token" in helper and "$GH_TOKEN" in helper and "$(" not in helper
    assert "GH_TOKEN" in env and "ANTHROPIC_API_KEY" in env


def test_k8s_secret_example_has_no_real_secrets() -> None:
    secret = next(d for d in _k8s_docs() if d["kind"] == "Secret")
    data = secret["stringData"]
    assert data["STEDRA_API_TOKEN"] == "REPLACE_ME"
    assert data["ANTHROPIC_API_KEY"] in ("", "REPLACE_ME")
    assert data["GH_TOKEN"] in ("", "REPLACE_ME")


def test_k8s_dex_uses_pinned_image_and_matching_issuer() -> None:
    dex = _deployment("dex")["spec"]["template"]["spec"]["containers"][0]
    assert dex["image"] == "ghcr.io/dexidp/dex:v2.41.1"
    configs = {d["metadata"]["name"]: d for d in _k8s_docs() if d["kind"] == "ConfigMap"}
    dex_config = yaml.safe_load(configs["dex"]["data"]["config.yml"])
    stedra_config = Config.model_validate(
        yaml.safe_load(configs["stedra-config"]["data"]["config.yml"])
    )
    assert stedra_config.auth.issuer == dex_config["issuer"]
    assert dex_config["issuer"].startswith("https://")


def test_k8s_kustomization_lists_every_manifest_but_the_secret_example() -> None:
    kustomization = yaml.safe_load((K8S / "kustomization.yaml").read_text())
    expected = set(K8S_FILES) - {"kustomization.yaml", "stedra-secret.example.yaml"}
    assert set(kustomization["resources"]) == expected


def _chart() -> dict[str, Any]:
    chart = yaml.safe_load((HELM / "Chart.yaml").read_text())
    assert isinstance(chart, dict)
    return chart


def test_helm_chart_metadata() -> None:
    chart = _chart()
    assert chart["apiVersion"] == "v2"
    assert chart["name"] == "stedra"
    (dex,) = chart["dependencies"]
    assert dex["name"] == "dex"
    assert dex["repository"] == "https://charts.dexidp.io"
    assert dex["condition"] == "dex.enabled"


def test_helm_values_have_expected_keys() -> None:
    values = yaml.safe_load((HELM / "values.yaml").read_text())
    assert set(values["image"]) >= {"repository", "tag", "pullPolicy"}
    assert "name" in values["server"]
    assert set(values["auth"]) >= {"issuer", "clientIds", "publicClientId", "adminGroups"}
    assert "corsOrigins" in values
    assert set(values["persistence"]) >= {"size", "storageClass"}
    assert set(values["ingress"]) >= {"enabled", "className", "host", "tls"}
    assert set(values["secrets"]) >= {"existingSecret", "anthropicApiKey", "ghToken", "apiToken"}
    assert "resources" in values
    assert values["dex"]["enabled"] is False
    # no default token: an empty value makes the chart refuse to render
    assert values["secrets"]["apiToken"] == ""


def test_helm_templates_exist() -> None:
    for name in (
        "_helpers.tpl",
        "configmap.yaml",
        "secret.yaml",
        "pvc.yaml",
        "deployment.yaml",
        "service.yaml",
        "ingress.yaml",
        "NOTES.txt",
    ):
        assert (HELM / "templates" / name).is_file(), name
    # Helm templates hold {{ }} and are deliberately not parsed as plain YAML
    deployment = (HELM / "templates" / "deployment.yaml").read_text()
    assert "type: Recreate" in deployment and "replicas: 1" in deployment
    assert "$GH_TOKEN" in deployment and "$(" not in deployment


def test_helm_data_claim_is_kept_or_brought() -> None:
    """``helm uninstall`` must not delete the database and audit; a claim can be brought."""
    pvc = (HELM / "templates" / "pvc.yaml").read_text()
    assert "helm.sh/resource-policy: keep" in pvc
    assert pvc.startswith("{{- if not .Values.persistence.existingClaim }}")
    assert pvc.rstrip().endswith("{{- end }}")
    deployment = (HELM / "templates" / "deployment.yaml").read_text()
    assert "claimName: {{ .Values.persistence.existingClaim | default (printf" in deployment
    values = yaml.safe_load((HELM / "values.yaml").read_text())
    assert values["persistence"]["existingClaim"] == ""
    for doc in (HELM / "README.md", ROOT / "docs" / "deploy.md"):
        text = doc.read_text()
        assert "helm.sh/resource-policy: keep" in text, doc
        assert "persistence.existingClaim" in text, doc


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
def test_helm_lint_and_template() -> None:
    chart = str(HELM)
    deps = subprocess.run(["helm", "dependency", "update", chart], capture_output=True, text=True)
    if deps.returncode != 0:
        pytest.skip(f"helm dependency update failed (no network?): {deps.stderr.strip()[:200]}")
    lint = subprocess.run(
        ["helm", "lint", chart, "--set", "secrets.apiToken=x"],
        capture_output=True,
        text=True,
    )
    assert lint.returncode == 0, lint.stdout + lint.stderr
    rendered = subprocess.run(
        ["helm", "template", "r", chart, "--set", "secrets.apiToken=x"],
        capture_output=True,
        text=True,
    )
    assert rendered.returncode == 0, rendered.stderr
    assert [d for d in yaml.safe_load_all(rendered.stdout) if d]
    refused = subprocess.run(["helm", "template", "r", chart], capture_output=True, text=True)
    assert refused.returncode != 0  # no apiToken, no existingSecret

    def ingress(*values: str) -> subprocess.CompletedProcess[str]:
        sets = [arg for v in ("secrets.apiToken=x", "ingress.enabled=true", *values)
                for arg in ("--set", v)]  # fmt: skip
        return subprocess.run(
            ["helm", "template", "r", chart, *sets], capture_output=True, text=True
        )

    assert "ingress.tls" in ingress().stderr  # tokens never over plain HTTP
    assert ingress("ingress.tls[0].secretName=t").returncode == 0
    assert ingress("ingress.tlsTerminatedUpstream=true").returncode == 0


def test_capacity_is_configured_everywhere() -> None:
    """The starting capacity is ``server.capacity`` in each deployment's config.yml."""
    values = yaml.safe_load((HELM / "values.yaml").read_text())
    assert values["server"]["capacity"] == 3
    configmap = (HELM / "templates" / "configmap.yaml").read_text()
    assert "capacity: {{ .Values.server.capacity | int }}" in configmap
    configs = {d["metadata"]["name"]: d for d in _k8s_docs() if d["kind"] == "ConfigMap"}
    k8s = Config.model_validate(yaml.safe_load(configs["stedra-config"]["data"]["config.yml"]))
    assert k8s.server.capacity == 3
    assert Config.model_validate(_yaml("stedra-config.yml")).server.capacity == 3
    assert "not by the chart" not in (ROOT / "docs" / "deploy.md").read_text()


def test_deploy_doc_covers_rotating_secrets() -> None:
    text = (ROOT / "docs" / "deploy.md").read_text()
    section = text[text.index("## Rotating secrets") :]
    section = section[: section.index("\n## ", 1)]
    for needed in (
        "STEDRA_API_TOKEN",
        "ANTHROPIC_API_KEY",
        "GH_TOKEN",
        "staticPasswords",
        "clientSecret",
        "### Docker Compose",
        "### Kubernetes",
        "### Helm",
        "rollout restart",
        "checksum/secret",
    ):
        assert needed in section, needed


def test_helm_secret_change_restarts_the_pod() -> None:
    """A Secret the chart creates is hashed into the pod template, so ``helm upgrade``
    restarts the pod when a secret value changes; a Secret the user brings is not hashed."""
    deployment = (HELM / "templates" / "deployment.yaml").read_text()
    checksum = (
        'checksum/secret: {{ include (print $.Template.BasePath "/secret.yaml") . | sha256sum }}'
    )
    assert checksum in deployment
    guard = deployment.index("{{- if not .Values.secrets.existingSecret }}")
    assert guard < deployment.index(checksum) < deployment.index("{{- end }}", guard)


def test_kubernetes_ships_no_password() -> None:
    """Dex refuses to start without the hash (checked against a live Dex v2.41.1)."""
    configs = {d["metadata"]["name"]: d for d in _k8s_docs() if d["kind"] == "ConfigMap"}
    (user,) = yaml.safe_load(configs["dex"]["data"]["config.yml"])["staticPasswords"]
    assert "hash" not in user
    env = {
        e["name"]: e["valueFrom"]["secretKeyRef"]
        for e in _deployment("dex")["spec"]["template"]["spec"]["containers"][0]["env"]
    }
    assert not env[user["hashFromEnv"]].get("optional")


def test_pods_get_no_service_account_token() -> None:
    pod = _deployment("stedra")["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    helm = (HELM / "templates" / "deployment.yaml").read_text()
    assert "automountServiceAccountToken: false" in helm


def test_engine_clis_are_pinned() -> None:
    text = (ROOT / "Dockerfile").read_text()
    assert "npm ci" in text and "npm install" not in text
    assert "cursor.com/install" not in text and "install.sh" not in text
    lock = json.loads((ROOT / "deploy" / "engines" / "package-lock.json").read_text())
    packages = {name: p for name, p in lock["packages"].items() if name}
    assert packages and all(p.get("integrity") for p in packages.values())
