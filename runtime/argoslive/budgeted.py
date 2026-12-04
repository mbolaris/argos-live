"""Fixed-budget task completion: evidence rules, never configuration changes."""
import json
import re

SUITE = 'mission-budget'
OUTPUT_TOKENS = 4096
BOUNDARY = 'correct task completion with the fixed per-model-call output limit and unchanged host retries; tools denied'
CONTRACT_100 = {'output_tokens': OUTPUT_TOKENS, 'thinking': True,
                'model': 'ollama/qwen3.8:27b', 'scope': 'per-model-call', 'boundary': BOUNDARY}
CONTRACT_101 = {'output_tokens': OUTPUT_TOKENS, 'thinking': True,
                'model_policy': 'exact configured local Ollama model',
                'scope': 'per-model-call', 'boundary': BOUNDARY}
CONTRACT = CONTRACT_100  # Backward-compatible name for the frozen 1.0.0 profile.
SUITE_VERSION_COUNTS = {'1.0.0': 24, '1.0.1': 30}
SUITE_VERSION_CONTRACTS = {'1.0.0': CONTRACT_100, '1.0.1': CONTRACT_101}
LOCAL_MODEL_TAG = re.compile(
    r'[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)*(?::[A-Za-z0-9][A-Za-z0-9_.-]*)?')
USAGE_KEYS = {'session_id', 'provider', 'model', 'output_tokens', 'total_output_tokens',
              'assistant_turns', 'incomplete_turn', 'no_visible_reply', 'replay_invalid'}


def contract_for_version(version):
    contract = SUITE_VERSION_CONTRACTS.get(version)
    if contract is None:
        raise ValueError('Unknown mission-budget version')
    return contract

def valid_generation_usage(value):
    return (isinstance(value, dict) and set(value) == {'last_output_tokens', 'total_output_tokens', 'assistant_turns'} and
            all(type(v) is int for v in value.values()) and
            0 <= value['last_output_tokens'] <= value['total_output_tokens'] <= 1048576 and
            1 <= value['assistant_turns'] <= 1000)

def generation_usage(agent):
    """Counters only; aggregate output may exceed a single call's limit."""
    try:
        value = {'last_output_tokens': agent['lastCallUsage']['output'],
                 'total_output_tokens': agent['usage']['output'], 'assistant_turns': agent['assistantTurns']}
        if valid_generation_usage(value):
            return value
    except (KeyError, TypeError):
        pass
    return None

def valid_usage(value):
    return (isinstance(value, dict) and set(value) == USAGE_KEYS and
            isinstance(value['session_id'], str) and
            re.fullmatch(r'[A-Za-z0-9-]{1,64}', value['session_id']) is not None and
            value['provider'] == 'ollama' and isinstance(value['model'], str) and
            re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}', value['model']) is not None and
            type(value['output_tokens']) is int and 0 < value['output_tokens'] <= 1048576 and
            type(value['total_output_tokens']) is int and value['output_tokens'] <= value['total_output_tokens'] <= 1048576 and
            type(value['assistant_turns']) is int and 1 <= value['assistant_turns'] <= 1000 and
            value['incomplete_turn'] is True and value['no_visible_reply'] is True and
            type(value['replay_invalid']) is bool)

def empty_turn_usage(stdout, *, session, expected_model):
    """Extract only current-turn identity and counters; never CLI text or credentials."""
    if len(stdout) > 1024**2:
        return None
    try:
        value = json.loads(stdout)
        body = value.get('result', value)
        meta = body['meta']
        agent = meta['agentMeta']
        rows = body['payloads']
        if (meta.get('error', {}).get('kind') != 'incomplete_turn' or
                meta.get('aborted') is not False or type(meta.get('replayInvalid', False)) is not bool or
                meta.get('finalAssistantMessageRawText') != '' or
                not isinstance(rows, list) or
                any(not isinstance(row, dict) or row.get('isError') is not True for row in rows) or
                agent.get('sessionId') != session or not expected_model or
                agent.get('provider') != 'ollama' or agent.get('model') != expected_model):
            return None
        usage = {'session_id': session, 'provider': 'ollama', 'model': expected_model,
                 'output_tokens': agent['lastCallUsage']['output'],
                 'total_output_tokens': agent['usage']['output'], 'assistant_turns': agent['assistantTurns'],
                 'incomplete_turn': True, 'no_visible_reply': True,
                 # OpenClaw marks incomplete turns non-replayable. This is a
                 # session lifecycle flag, not evidence that usage is invalid.
                 'replay_invalid': meta.get('replayInvalid', False)}
        return usage if valid_usage(usage) else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None

def require_configuration(receipt, contract=None):
    """Refuse incompatible settings; never write or resolve a different profile."""
    contract = CONTRACT if contract is None else contract
    model = receipt.get('model', {}) if isinstance(receipt, dict) else {}
    metadata = model.get('metadata', {}) if isinstance(model, dict) else {}
    generation = receipt.get('configured_generation', {}) if isinstance(receipt, dict) else {}
    primary = model.get('primary') if isinstance(model, dict) else None
    expected_model = contract.get('model')
    model_ok = (primary == expected_model if expected_model is not None else
                isinstance(primary, str) and primary.startswith('ollama/') and
                LOCAL_MODEL_TAG.fullmatch(primary.removeprefix('ollama/')) is not None)
    if (not isinstance(model, dict) or not model_ok or
            not isinstance(metadata, dict) or type(metadata.get('maxTokens')) is not int or
            metadata.get('maxTokens') != OUTPUT_TOKENS or metadata.get('reasoning') is not True or
            not isinstance(generation, dict)):
        raise ValueError('mission-budget model and 4096-token thinking profile do not match this suite version')
    thinking = []
    for scope, values in generation.items():
        if scope == 'provider_maxTokens' and (type(values) is not int or values != OUTPUT_TOKENS):
            raise ValueError('mission-budget output budget differs from its contract')
        if not isinstance(values, dict):
            continue
        for key in ('num_predict', 'maxTokens'):
            if key in values and (type(values[key]) is not int or values[key] != OUTPUT_TOKENS):
                raise ValueError('mission-budget output budget differs from its contract')
        for key in ('think', 'thinking'):
            if key in values:
                thinking.append(values[key])
    if not thinking or any(value is not True for value in thinking):
        raise ValueError('mission-budget requires unchanged think=true')

def exhaustion_evidence(usage, receipt, *, contract=None):
    contract = CONTRACT if contract is None else contract
    require_configuration(receipt, contract)
    expected_model = receipt['model']['primary'].removeprefix('ollama/')
    if (not valid_usage(usage) or usage['output_tokens'] != OUTPUT_TOKENS or
            usage['model'] != expected_model):
        return None
    return dict(usage, schema='argos-budget-exhaustion/2', limit_tokens=OUTPUT_TOKENS,
                config_sha256=receipt['sha256'])

def valid_evidence(evidence, *, config_sha256, contract=None, expected_model=None):
    contract = CONTRACT if contract is None else contract
    if not isinstance(evidence, dict):
        return False
    schema = evidence.get('schema')
    keys = USAGE_KEYS if schema == 'argos-budget-exhaustion/2' else USAGE_KEYS - {'replay_invalid'}
    if schema not in ('argos-budget-exhaustion/1', 'argos-budget-exhaustion/2') or set(evidence) != keys | {'schema', 'limit_tokens', 'config_sha256'}:
        return False
    usage = {key: evidence[key] for key in keys}
    if schema == 'argos-budget-exhaustion/1':
        # Original receipts were emitted only when replayInvalid was not true.
        usage['replay_invalid'] = False
    if expected_model is None:
        expected_model = contract.get('model')
        if isinstance(expected_model, str) and expected_model.startswith('ollama/'):
            expected_model = expected_model.removeprefix('ollama/')
    model_ok = (evidence.get('model') == expected_model if expected_model is not None else
                isinstance(evidence.get('model'), str) and
                re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', evidence['model']) is not None)
    return (isinstance(config_sha256, str) and re.fullmatch(r'[0-9a-f]{64}', config_sha256) is not None and
            valid_usage(usage) and
            type(evidence['limit_tokens']) is int and evidence['limit_tokens'] == OUTPUT_TOKENS and evidence['output_tokens'] == OUTPUT_TOKENS and
            model_ok and
            evidence['config_sha256'] == config_sha256)
