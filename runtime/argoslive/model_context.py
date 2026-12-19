"""The context size Argos's own Ollama service loads a model at.

OpenClaw takes the smaller of the configured context window and the context
Ollama reports for the loaded model. If Argos always loaded the model at a fixed
size, a larger configured window would never be used: on December 18, 2026 a
27B model configured for 65,536 tokens was compacted at about 32,000 because the
startup check and the owned service loaded it at 32,768.
"""
import json
from pathlib import Path

DEFAULT_CONTEXT_TOKENS = 32768
MIN_CONTEXT_TOKENS = 2048
MAX_CONTEXT_TOKENS = 262144


def _positive(value):
    return value if type(value) is int and MIN_CONTEXT_TOKENS <= value <= MAX_CONTEXT_TOKENS else None


def configured_context_tokens(config_path, model):
    """The model's configured Ollama context, or the default when it is absent or invalid.

    Reads the Ollama provider row for `model` (with or without the `ollama/` prefix) and
    prefers its `params.num_ctx` (what OpenClaw sends Ollama) over `contextWindow`.
    """
    try:
        config = json.loads(Path(config_path).read_text(encoding='utf-8'))
        rows = config['models']['providers']['ollama']['models']
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_CONTEXT_TOKENS
    tag = model[len('ollama/'):] if isinstance(model, str) and model.startswith('ollama/') else model
    if not isinstance(rows, list) or not isinstance(tag, str):
        return DEFAULT_CONTEXT_TOKENS
    for row in rows:
        if isinstance(row, dict) and row.get('id') == tag:
            params = row.get('params') if isinstance(row.get('params'), dict) else {}
            return (_positive(params.get('num_ctx')) or _positive(row.get('contextWindow'))
                    or DEFAULT_CONTEXT_TOKENS)
    return DEFAULT_CONTEXT_TOKENS
