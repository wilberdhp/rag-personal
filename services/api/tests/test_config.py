"""Pruebas de la configuración (pydantic-settings)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_default_paths_derive_from_data_dir(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path / "data", _env_file=None)
    assert settings.database_url == f"sqlite:///{(tmp_path / 'data' / 'metadata' / 'app.db').as_posix()}"
    assert settings.database_path == tmp_path / "data" / "metadata" / "app.db"


def test_cors_origins_parsed_as_list() -> None:
    settings = Settings(cors_origins="http://a:5173, http://b:5173,", _env_file=None)
    assert settings.cors_origin_list == ["http://a:5173", "http://b:5173"]


def test_chunk_overlap_must_be_smaller_than_chunk_size() -> None:
    with pytest.raises(ValidationError):
        Settings(chunk_size_tokens=256, chunk_overlap_tokens=256, _env_file=None)


def test_models_are_configurable() -> None:
    settings = Settings(chat_model="qwen3:8b", embedding_model="nomic-embed-text", _env_file=None)
    assert settings.chat_model == "qwen3:8b"
    assert settings.embedding_model == "nomic-embed-text"


def test_services_default_to_localhost() -> None:
    settings = Settings(_env_file=None)
    assert settings.ollama_url.startswith("http://127.0.0.1")
    assert settings.qdrant_url.startswith("http://127.0.0.1")
    assert settings.host == "127.0.0.1"
