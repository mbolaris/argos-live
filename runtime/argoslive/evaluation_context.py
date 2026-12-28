"""Tool-free evaluation state, never an owner gateway session.

The fixed suites measure text answers (including proposed tool-call JSON), not
execution. A fresh HOME/state directory keeps interrupted evaluation work out of
the everyday gateway's durable queue. Deny policy is enforced by OpenClaw; it is
not a request that the model voluntarily refrain from using its normal tools.
"""
from contextlib import contextmanager, closing
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import sqlite3
from urllib.parse import urlsplit

from . import storage

EXECUTION_PATH = 'openclaw embedded; ephemeral state; tools denied; v2'
WORKSPACE_FILES = ('AGENTS.md', 'SOUL.md', 'IDENTITY.md', 'USER.md', 'TOOLS.md')
FILE_LIMIT = 1024 * 1024
DEFAULT_SETTINGS = ('bootstrapMaxChars', 'bootstrapTotalMaxChars', 'contextTokens', 'thinkingDefault')
# Pinned local request/runtime controls. Never transport, routing, headers,
# credentials, plugins, external harnesses or tool policy.
NUMERIC_PARAMS = frozenset(('temperature', 'topP', 'maxTokens', 'seed', 'frequencyPenalty', 'presencePenalty',
    'num_ctx', 'num_keep', 'num_predict', 'top_k', 'top_p', 'min_p', 'typical_p', 'repeat_last_n',
    'repeat_penalty', 'presence_penalty', 'frequency_penalty', 'num_batch', 'num_gpu', 'main_gpu', 'num_thread'))
BOOL_PARAMS = frozenset(('use_mmap', 'truncate', 'shift', 'streaming'))
THINK_LEVELS = frozenset(('off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'adaptive', 'max', 'ultra', 'disabled', 'none'))


def parameters(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError('Evaluation generation parameters must be an object')
    for key, setting in value.items():
        valid = False
        if key in NUMERIC_PARAMS:
            valid = type(setting) in (int, float) and math.isfinite(setting)
        elif key in BOOL_PARAMS:
            valid = type(setting) is bool
        elif key in ('think', 'thinking'):
            valid = type(setting) is bool or isinstance(setting, str) and setting in THINK_LEVELS
        elif key == 'stop':
            valid = isinstance(setting, str) or (isinstance(setting, list) and all(isinstance(x, str) for x in setting))
        elif key == 'format':
            valid = setting == 'json' or isinstance(setting, dict)
        elif key == 'keep_alive':
            # Kept as configuration evidence; a native request probe must still
            # establish which options the pinned provider actually exercised.
            valid = type(setting) in (int, float) and math.isfinite(setting) or isinstance(setting, str)
        if not valid:
            raise ValueError('Unsupported or invalid evaluation generation parameter')
    if len(json.dumps(value, allow_nan=False).encode()) > 65536:
        raise ValueError('Evaluation generation parameters exceed the limit')
    return copy.deepcopy(value)


def chat_model(home):
    """The model that answers the owner's chat, or None when it cannot be read.

    Argos's own test selection can differ from the main assistant's model.
    """
    try:
        config = json.loads(storage.safe_local(Path(home) / '.openclaw/openclaw.json').read_bytes())
        roster = config['agents']
        main = (roster['entries'].get('main', {}) if 'entries' in roster else
                next((row for row in roster.get('list', []) if row.get('id') == 'main'), {}))
        selected = main['model'] if 'model' in main else roster['defaults']['model']
        identity = selected if isinstance(selected, str) else selected['primary']
        provider, _, tag = identity.partition('/')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not tag or len(tag) > 200 or not tag.isprintable():
        return None
    return tag if provider in ('ollama', 'ollama-archive', 'llamacpp') else identity


def chat_has_own_model(home):
    """True when the main assistant has its own model setting, so a model switch does not change chat."""
    try:
        roster = json.loads(storage.safe_local(Path(home) / '.openclaw/openclaw.json').read_bytes())['agents']
        main = (roster['entries'].get('main', {}) if 'entries' in roster else
                next((row for row in roster.get('list', []) if row.get('id') == 'main'), {}))
        return 'model' in main
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def campaign_model_blocker(config, model):
    """Why an improvement campaign would refuse the default model, or None.

    Campaigns test the default model whatever answers chat, so this applies the
    same projection and equality check as the private campaign profile, before
    chat is paused.
    """
    try:
        if configuration_from(config)['agents']['defaults']['model']['primary'] == f'ollama/{model}':
            return None
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return (f'Improvement campaigns cannot use the default model in the assistant settings. '
            f'Set the default to {model} to run one; chat is not affected.')


def configuration(home, *, model_tag=None, recipe=None, output_tokens=None):
    """Build the same bounded model configuration for copying and provenance."""
    original = json.loads(storage.safe_local(Path(home) / '.openclaw/openclaw.json').read_bytes())
    return configuration_from(original, model_tag=model_tag, recipe=recipe, output_tokens=output_tokens)


def configuration_from(original, *, model_tag=None, recipe=None, output_tokens=None):
    """Pure projection, also used to verify a host's immutable config snapshot.

    output_tokens is the answer limit of a test that fixes its own. It replaces
    the owner's limit in this private copy only.
    """
    defaults = original['agents']['defaults']
    roster = original['agents']
    main = (roster['entries'].get('main', {}) if 'entries' in roster else
            next((row for row in roster.get('list', []) if row.get('id') == 'main'), {}))
    # Tests and campaigns measure the default model, which startup requires to
    # match Argos's own selection. The main agent's override is the owner's
    # choice for chat, so changing it neither redirects nor blocks a test.
    selected = defaults['model']
    active_primary = selected if isinstance(selected, str) else selected['primary']
    if not isinstance(active_primary, str) or '/' not in active_primary:
        raise ValueError('Evaluation requires a configured local model identity')
    if model_tag is None:
        identity = active_primary
    elif isinstance(model_tag, str) and model_tag.startswith('llamacpp/'):
        identity = model_tag
    else:
        # Existing evaluation callers pass exact Ollama tags without a provider.
        identity = 'ollama/' + model_tag if isinstance(model_tag, str) else ''
    provider_name, separator, tag = identity.partition('/')
    if (not separator or provider_name not in ('ollama', 'llamacpp') or not tag or len(identity) > 512 or
            any(char.isspace() or ord(char) < 32 for char in identity) or '\\' in identity or
            any(part in ('.', '..') for part in tag.split('/'))):
        raise ValueError('Choose an exact configured local model identity')

    providers = original['models']['providers']
    provider = providers.get(provider_name)
    if not isinstance(provider, dict):
        raise ValueError('Configured local model provider is unavailable')
    inherited_model_profile = False
    if provider_name == 'ollama':
        tag_pattern = r'[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)*(?::[A-Za-z0-9][A-Za-z0-9_.-]*)?'
        if re.fullmatch(tag_pattern, tag) is None:
            raise ValueError('Choose an exact local Ollama model tag')
        origin = urlsplit(provider.get('baseUrl', ''))
        if (origin.scheme != 'http' or origin.hostname != '127.0.0.1' or
                origin.port != 11434 or origin.username or origin.password or
                origin.query or origin.fragment or origin.path not in ('', '/')):
            raise ValueError('Evaluation requires the owned localhost model server')
        rows = provider.get('models')
        if not isinstance(rows, list):
            raise ValueError('Configured model metadata is unavailable')
        selected_row = next((row for row in rows if isinstance(row, dict) and row.get('id') == tag), None)
        if selected_row is None:
            if model_tag is None or not active_primary.startswith('ollama/'):
                raise ValueError('Configured model metadata is unavailable')
            active_tag = active_primary.removeprefix('ollama/')
            active_row = next((row for row in rows if isinstance(row, dict) and row.get('id') == active_tag), None)
            if active_row is None:
                raise ValueError('Configured model metadata is unavailable')
            # An unregistered Ollama candidate inherits the active model's
            # bounded profile without changing the owner's persistent roster.
            selected_row = copy.deepcopy(active_row)
            selected_row.update(id=tag, name=tag, reasoning=True)
            inherited_model_profile = True
        primary = identity
    else:
        # Qwen4 is served by the reviewed local llama.cpp OpenAI-compatible
        # endpoint. Never copy an arbitrary provider URL or credential.
        origin = urlsplit(provider.get('baseUrl', ''))
        if (provider.get('api') != 'openai-completions' or origin.scheme != 'http' or
                origin.hostname != '127.0.0.1' or origin.port != 9931 or
                origin.path != '/v1' or origin.username or origin.password or
                origin.query or origin.fragment):
            raise ValueError('Evaluation requires the reviewed local llama.cpp endpoint')
        policy = defaults.get('modelPolicy')
        allow = policy.get('allow', []) if isinstance(policy, dict) else []
        configured_models = defaults.get('models', {})
        if (not isinstance(allow, list) or identity not in allow or
                not isinstance(configured_models, dict) or identity not in configured_models):
            raise ValueError('The exact llama.cpp model must be explicitly allowlisted')
        rows = provider.get('models')
        if not isinstance(rows, list):
            raise ValueError('Configured model metadata is unavailable')
        selected_row = next((row for row in rows if isinstance(row, dict) and row.get('id') == tag), None)
        if selected_row is None:
            raise ValueError('Configured model metadata is unavailable')
        if selected_row.get('api') not in (None, 'openai-completions'):
            raise ValueError('Configured llama.cpp model API does not match the reviewed local endpoint')
        primary = identity

    model = {key: copy.deepcopy(selected_row[key]) for key in
             ('id', 'name', 'api', 'reasoning', 'input', 'cost', 'contextWindow', 'contextTokens', 'maxTokens')
             if key in selected_row}
    model['params'] = parameters(selected_row.get('params'))
    default_models = defaults.get('models', {})
    main_models = main.get('models', {})
    if not isinstance(default_models, dict) or not isinstance(main_models, dict):
        raise ValueError('Evaluation model settings must be objects')
    active_ollama_primary = active_primary if active_primary.startswith('ollama/') else None
    default_model_key = (active_ollama_primary if inherited_model_profile and primary not in default_models
                         else primary)
    main_model_key = (active_ollama_primary if inherited_model_profile and primary not in main_models
                      else primary)
    copied = {key: copy.deepcopy(defaults[key]) for key in DEFAULT_SETTINGS if key in defaults}
    copied.update(model={'primary': primary}, skipBootstrap=True,
                  params=parameters(defaults.get('params')),
                  models={primary: {'agentRuntime': {'id': 'openclaw'},
                                    'params': parameters(default_models.get(default_model_key, {}).get('params'))}})
    if provider_name == 'llamacpp':
        copied['modelPolicy'] = {'allow': [primary]}
    agent = {'params': parameters(main.get('params')),
             'models': {primary: {'params': parameters(main_models.get(main_model_key, {}).get('params'))}}}
    if provider_name == 'ollama':
        local = {'baseUrl': 'http://127.0.0.1:11434', 'apiKey': 'ollama-local',
                 'api': 'ollama', 'models': [model]}
    else:
        local = {'baseUrl': 'http://127.0.0.1:9931/v1', 'apiKey': 'local-evaluation-only',
                 'api': 'openai-completions', 'models': [model]}
    if 'maxTokens' in provider and recipe is None:
        local['maxTokens'] = provider['maxTokens']
    if recipe is not None:
        from . import recipe as recipe_mod
        resolved = recipe_mod.validate(copy.deepcopy(recipe))
        if resolved['thinking']:
            raise ValueError('Thinking-enabled recipes are supported only by model-only ability benchmarks')
        if provider_name == 'llamacpp':
            # A custom OpenAI-compatible route uses catalog metadata for its
            # effective context and output caps. Ollama's options are not portable.
            model['contextTokens'] = resolved['context']
            model['maxTokens'] = resolved['output_cap']
            model['params'].update(maxTokens=resolved['output_cap'],
                                   temperature=resolved['temperature'], seed=resolved['seed'])
        else:
            model['params'].update(num_ctx=resolved['context'], num_predict=resolved['output_cap'],
                                   temperature=resolved['temperature'], seed=resolved['seed'],
                                   think=resolved['thinking'])
        copied['params'].update(model['params'])
        copied['models'][primary]['params'].update(model['params'])
        agent['params'].update(model['params'])
        agent['models'][primary]['params'].update(model['params'])
    if output_tokens is not None:
        if recipe is not None:
            raise ValueError('A recipe sets its own answer limit, so it cannot run a test with a fixed one')
        for params in (copied['params'], copied['models'][primary]['params'], model['params'],
                       agent['params'], agent['models'][primary]['params']):
            params.pop('maxTokens', None)
            params.pop('num_predict', None)
        model['maxTokens'] = output_tokens
        if 'maxTokens' in local:
            local['maxTokens'] = output_tokens
    return {'agents': {'defaults': copied, 'entries': {'main': agent}},
            'models': {'providers': {provider_name: local}},
            'tools': {'deny': ['*'], 'toolSearch': False},
            'plugins': {'allow': ['ollama'], 'entries': {'ollama': {'enabled': True}}, 'slots': {'memory': 'none'}},
            'skills': {'allowBundled': []}}

def configuration_receipt(home, *, model_tag=None, recipe=None, output_tokens=None):
    return receipt_from(configuration(home, model_tag=model_tag, recipe=recipe, output_tokens=output_tokens))


def owner_configuration_sha256(home, *, model_tag=None):
    """Fingerprint the owner's own settings, to notice an edit during a run.

    A run that names its model does not use the default, so the default may be
    one evaluations cannot run, such as an archive model. It is still
    fingerprinted; the named model has its own full receipt. The model that
    answers chat plays no part in a test, so it is left out.
    """
    original = json.loads(storage.safe_local(Path(home) / '.openclaw/openclaw.json').read_bytes())
    try:
        return receipt_from(configuration_from(original))['sha256']
    except ValueError:
        if model_tag is None:
            raise
    selection = {'defaults': original['agents']['defaults'].get('model')}
    return hashlib.sha256(('unsupported-selection:' + json.dumps(selection, sort_keys=True)).encode()).hexdigest()


def receipt_from(config):
    defaults = config['agents']['defaults']
    primary = defaults['model']['primary']
    agent = config['agents']['entries']['main']
    provider_name = primary.partition('/')[0]
    provider = config['models']['providers'][provider_name]
    model = provider['models'][0]
    generation = {'defaults': {key: defaults[key] for key in DEFAULT_SETTINGS if key in defaults},
                  'default_params': defaults['params'], 'model_params': defaults['models'][primary]['params'],
                  'agent_params': agent['params'], 'agent_model_params': agent['models'][primary]['params'],
                  'provider_model_params': model['params']}
    if 'maxTokens' in provider:
        generation['provider_maxTokens'] = provider['maxTokens']
    generation = copy.deepcopy(generation)
    # Stop text or JSON schemas may contain private input. Retain a digest,
    # never publish their content in an otherwise safe configuration receipt.
    for scope in generation.values():
        if isinstance(scope, dict):
            for key in ('stop', 'format'):
                if key in scope:
                    scope[key] = {'sha256': hashlib.sha256(json.dumps(scope[key], sort_keys=True).encode()).hexdigest()}
    return {'sha256': hashlib.sha256(json.dumps(config, sort_keys=True, allow_nan=False).encode()).hexdigest(),
            'model': {'primary': primary, 'metadata': {key: value for key, value in model.items()
                                                      if key not in ('id', 'name', 'cost', 'params')}},
            'configured_generation': generation}


def workspace_context_receipt(workspace):
    """Hash presence and bytes of copied persona inputs other than AGENTS.md."""
    workspace = Path(workspace)
    entries = []
    for name in WORKSPACE_FILES:
        if name == 'AGENTS.md':
            continue
        path = storage.safe_local(workspace / name)
        if not path.exists() and not path.is_symlink():
            entries.append({'name': name, 'present': False})
            continue
        if path.is_symlink() or not path.is_file() or path.stat().st_size > FILE_LIMIT:
            raise ValueError('Evaluation workspace input is not a bounded regular file')
        raw = path.read_bytes()
        if len(raw) > FILE_LIMIT:
            raise ValueError('Evaluation workspace input exceeds the limit')
        entries.append({'name': name, 'present': True, 'sha256': hashlib.sha256(raw).hexdigest()})
    return hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def require_no_legacy_trials(home):
    """Refuse restart over pending old gateway evaluations; never rewrite evidence."""
    for candidate in (Path(home) / '.openclaw/agents').glob('*/agent/openclaw-agent.sqlite'):
        path = storage.safe_local(candidate)
        try:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as database:
                pending = database.execute(
                    "SELECT 1 FROM session_nodes WHERE session_key LIKE 'agent:%:argos-trial-%' "
                    "AND (status IS NULL OR status NOT IN ('done','completed','failed','cancelled','aborted')) LIMIT 1"
                ).fetchone()
        except sqlite3.Error:
            raise ValueError('Evaluation session recovery requires owner review; gateway was not started') from None
        if pending:
            raise ValueError('A legacy evaluation is pending; review recovery before starting the gateway')


@contextmanager
def isolated(home, workspace, *, model_tag=None, recipe=None, output_tokens=None):
    """Copy bounded instruction/persona inputs, never credentials or session state."""
    home, workspace = Path(home), Path(workspace)
    config = configuration(home, model_tag=model_tag, recipe=recipe, output_tokens=output_tokens)
    with tempfile.TemporaryDirectory(prefix='argos-evaluation-') as temporary:
        root = Path(temporary)
        work = root / '.openclaw/workspace'
        work.mkdir(parents=True, mode=0o700)
        for name in WORKSPACE_FILES:
            source = workspace / name
            if not source.exists() and not source.is_symlink():
                continue
            source = storage.safe_local(source)
            if not source.is_file() or source.stat().st_size > FILE_LIMIT:
                raise ValueError('Evaluation workspace input is not a bounded regular file')
            raw = source.read_bytes()
            if len(raw) > FILE_LIMIT:
                raise ValueError('Evaluation workspace input exceeds the limit')
            (work / name).write_bytes(raw)
        if recipe is not None and recipe.get('instructions'):
            agents = work / 'AGENTS.md'
            prior = agents.read_text(encoding='utf-8') if agents.exists() else ''
            agents.write_text(prior.rstrip() + '\n\n' + recipe['instructions'] + '\n', encoding='utf-8')
        config['agents']['defaults']['workspace'] = str(work)
        path = root / '.openclaw/openclaw.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        path.chmod(0o600)
        yield root, path, work
