from void.runtime.model_route import is_auto, pick_model, wants_code_model


def test_auto_picks_chat_and_code_models() -> None:
    installed = ["ollama/gemma4:12b", "ollama/qwen3:14b", "ollama/gpt-oss:20b"]
    assert is_auto("auto") and is_auto("ollama/auto")
    assert pick_model("hello", installed) == "ollama/gemma4:12b"
    assert pick_model("create a website about Formula 1", installed, code=True) == "ollama/gpt-oss:20b"
    assert wants_code_model("Can you create a designer website about Formula 1?")
    assert not wants_code_model("What is the capital of France?")
