"""Motor RAG: embeddings, recuperación híbrida, ranking, contexto y generación.

Fase 1 solo necesita la conectividad con Qdrant (``qdrant_service.py``).
Las piezas siguientes se implementan en la Fase 3 sobre estos módulos:

- ``embeddings/``   → EmbeddingGemma vía Ollama, lotes y validación de dimensiones.
- ``retrieval/``    → búsqueda vectorial (Qdrant) + léxica (BM25/FTS5).
- ``ranking/``      → fusión Reciprocal Rank Fusion y filtrado de redundantes.
- ``context/``      → construcción del contexto respetando el límite del modelo.
- ``generation/``   → respuestas fundamentadas con citas basadas en metadatos.
"""
