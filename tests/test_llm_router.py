from src.config import load_config
from src.llm_router import LLMRouter


def test_router_prefers_free_model(tmp_path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text("{}", encoding="utf-8")
    config = load_config(str(config_file))
    router = LLMRouter(config)

    route = router.choose_route(complexity_score=2, has_history_failures=False)

    assert route.planner_key == "github_models_gpt5mini"
    assert route.reporter_key == "github_models_gpt5mini"
