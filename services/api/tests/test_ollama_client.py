"""Pruebas del cliente Ollama con transporte HTTP simulado."""

from __future__ import annotations

import asyncio

import httpx

from app.llm.ollama_client import OllamaClient, model_matches


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/version":
        return httpx.Response(200, json={"version": "0.9.0-test"})
    if request.url.path == "/api/tags":
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "gemma4:12b",
                        "size": 8_100_000_000,
                        "details": {
                            "parameter_size": "12.2B",
                            "quantization_level": "Q4_K_M",
                            "family": "gemma4",
                        },
                    },
                    {
                        "name": "embeddinggemma:latest",
                        "size": 320_000_000,
                        "details": {"parameter_size": "308M", "family": "embeddinggemma"},
                    },
                ]
            },
        )
    return httpx.Response(404, json={"error": "not found"})


def _client() -> OllamaClient:
    return OllamaClient("http://ollama.test", transport=httpx.MockTransport(_handler))


def test_ping_returns_version() -> None:
    ping = asyncio.run(_client().ping())
    assert ping.reachable is True
    assert ping.version == "0.9.0-test"
    assert ping.latency_ms is not None


def test_list_models_parses_tags() -> None:
    models = asyncio.run(_client().list_models())
    assert [m.name for m in models] == ["gemma4:12b", "embeddinggemma:latest"]
    assert models[0].parameter_size == "12.2B"
    assert models[0].quantization_level == "Q4_K_M"


def test_model_matching_rules() -> None:
    assert model_matches("gemma4:12b", "gemma4:12b")
    assert not model_matches("gemma4:12b", "gemma4:26b")
    assert model_matches("embeddinggemma", "embeddinggemma:latest")  # sin tag → latest
    assert not model_matches("embeddinggemma", "qwen3:4b")
    assert not model_matches("", "gemma4:12b")


def test_check_installed_three_states() -> None:
    tags = ["gemma4:12b", "embeddinggemma:latest"]
    client = _client()
    assert client.check_installed("gemma4:12b", tags) is True
    assert client.check_installed("embeddinggemma", tags) is True
    assert client.check_installed("gemma4:26b", tags) is False
    assert client.check_installed(None, tags) is None


def test_unreachable_ollama_reports_not_reachable() -> None:
    client = OllamaClient("http://127.0.0.1:59993", timeout=0.2)
    ping = asyncio.run(client.ping())
    assert ping.reachable is False
    assert ping.detail  # mensaje comprensible
