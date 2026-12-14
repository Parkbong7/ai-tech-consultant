from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_render_blueprint_yaml_is_valid_and_free_tier_ready() -> None:
    blueprint_path = REPO_ROOT / "render.yaml"
    assert blueprint_path.exists()
    parsed = yaml.safe_load(blueprint_path.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)

    services = parsed.get("services")
    assert isinstance(services, list) and len(services) == 4

    by_name = {svc["name"]: svc for svc in services}
    expected_names = {
        "ai-tech-consultant-kb",
        "ai-tech-consultant-inbox",
        "ai-tech-consultant-scope",
        "ai-tech-consultant-frontend",
    }
    assert set(by_name.keys()) == expected_names

    # Backends use free plan, health checks, and never hardcode secrets.
    for backend in (
        "ai-tech-consultant-kb",
        "ai-tech-consultant-inbox",
        "ai-tech-consultant-scope",
    ):
        svc = by_name[backend]
        assert svc["plan"] == "free"
        assert svc["healthCheckPath"] == "/health"
        env_map = {item["key"]: item for item in svc["envVars"]}
        assert env_map["GEMINI_API_KEY"].get("sync") is False
        assert "value" not in env_map["GEMINI_API_KEY"]

        # Verify fromService links resolve to valid services in this Blueprint.
        for item in svc["envVars"]:
            if "fromService" in item:
                assert item["fromService"]["name"] in expected_names

    # Knowledge Brain preserves 384-dim all-MiniLM space, restores index at build, and enforces non-empty health check.
    kb_svc = by_name["ai-tech-consultant-kb"]
    assert "ensure_vector_index_ready" in kb_svc["buildCommand"]
    kb_env = {item["key"]: item for item in kb_svc["envVars"]}
    assert kb_env["EMBEDDING_PROVIDER"]["value"] == "onnx-minilm"
    assert kb_env["EMBEDDING_MODEL_NAME"]["value"] == "all-MiniLM-L6-v2"
    assert kb_env["KNOWLEDGE_BRAIN_REQUIRE_INDEX"]["value"] == "true"

    # Frontend Static Site has SPA rewrite and all 3 Vite API URLs wired via fromService.
    fe = by_name["ai-tech-consultant-frontend"]
    assert fe["runtime"] == "static"
    assert fe["staticPublishPath"] == "frontend/dist"
    assert {"type": "rewrite", "source": "/*", "destination": "/index.html"} in fe["routes"]
    fe_env = {item["key"]: item for item in fe["envVars"]}
    assert fe_env["VITE_KNOWLEDGE_BRAIN_API_URL"]["fromService"]["name"] == "ai-tech-consultant-kb"
    assert fe_env["VITE_INBOX_AGENT_API_URL"]["fromService"]["name"] == "ai-tech-consultant-inbox"
    assert fe_env["VITE_MEETING_TO_SCOPE_API_URL"]["fromService"]["name"] == "ai-tech-consultant-scope"
