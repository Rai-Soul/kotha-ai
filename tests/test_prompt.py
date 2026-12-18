"""The prompt builds for the default and the example business, with website sections."""

import importlib


def _prompt(monkeypatch, **env):
    for k in ("PROMPT_FILE", "KNOWLEDGE_FILE", "LANGUAGE_RULE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import prompt

    return importlib.reload(prompt)


def test_default_prompt_builds(monkeypatch):
    p = _prompt(monkeypatch)
    text = p.build_prompt()
    assert "save_lead" in text and "LANGUAGE" in text


def test_example_prompt_builds(monkeypatch):
    p = _prompt(monkeypatch, PROMPT_FILE="examples/prompt.example.md",
                KNOWLEDGE_FILE="examples/knowledge.example.json", LANGUAGE_RULE="off")
    text = p.build_prompt()
    assert "{knowledge}" not in text and "{business}" not in text
    assert not text.startswith("LANGUAGE")


def test_website_section_quotes_the_name(monkeypatch):
    p = _prompt(monkeypatch)
    text = p.build_prompt(web_page="/visa", caller_name="Rina")
    assert '"Rina"' in text and "WEBSITE CALL" in text
