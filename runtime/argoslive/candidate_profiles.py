"""Explicit, opt-in profiles for archived model compatibility tests."""
from dataclasses import dataclass
import copy
import ipaddress
import re
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Profile:
    tag: str
    title: str
    reasoning: bool
    context: int = 2048
    output: int = 512

    def options(self):
        return {'num_ctx': self.context, 'num_predict': self.output, 'temperature': 0, 'seed': 1}

    @property
    def think(self):
        # Only request the setting when the backend advertises support.
        return False if self.reasoning else None


PROFILES = {
    'muse-glimmer-unbound:1.5-q4': Profile('muse-glimmer-unbound:1.5-q4', 'Muse Glimmer 1.5 Unbound Q4', False),
    'qwen4-unbound:v2-q4': Profile('qwen4-unbound:v2-q4', 'Qwen4 Unbound v2 Q4', True),
    'qwen3.8:27b': Profile('qwen3.8:27b', 'Qwen3.8 deployed baseline', True),
}


def resolve(tag):
    try:
        return PROFILES[tag]
    except (KeyError, TypeError):
        raise ValueError('Unknown candidate profile') from None


def verify(client, tag, digest):
    """Require an exact local tag and caller-pinned Ollama manifest digest."""
    profile = resolve(tag)
    if not isinstance(digest, str) or not re.fullmatch(r'(?:sha256:)?[a-f0-9]{64}', digest):
        raise ValueError('A pinned Ollama manifest digest is required')
    matches = [m for m in client.list().get('models', []) if m.get('name') == tag]
    if len(matches) != 1 or matches[0].get('digest', '').removeprefix('sha256:') != digest.removeprefix('sha256:'):
        raise ValueError('Candidate tag or digest differs')
    meta = client.show(tag)
    if meta.get('remote_host') or meta.get('remote_model'):
        raise ValueError('Remote models are not allowed')
    capabilities = meta.get('capabilities', [])
    if 'completion' not in capabilities or ('thinking' in capabilities) != profile.reasoning:
        raise ValueError('Candidate capabilities differ from profile')
    return profile, capabilities


def openclaw_entry(tag):
    """Build an explicit experimental profile for a separate lab configuration."""
    profile = resolve(tag)
    return {'id': tag, 'name': profile.title, 'contextWindow': profile.context,
            'maxTokens': profile.output, 'reasoning': profile.reasoning,
            'input': ['text'], 'params': {'num_ctx': profile.context}}


def lab_config(source, tag, endpoint):
    """Return a separate lab configuration using the existing tool permissions."""
    profile = resolve(tag)
    url = urlsplit(endpoint)
    try:
        loopback = ipaddress.ip_address(url.hostname or '').is_loopback
    except ValueError:
        loopback = False
    if (url.scheme != 'http' or not loopback or url.username or url.password
            or url.path not in ('', '/') or url.query or url.fragment or not url.port):
        raise ValueError('A loopback HTTP endpoint with an explicit port is required')
    cfg = copy.deepcopy(source)
    providers = cfg['models']['providers']
    if set(providers) != {'ollama'}:
        raise ValueError('Lab source must have only the Ollama provider')
    primary = cfg['agents']['defaults']['model']
    if primary.get('fallbacks'):
        raise ValueError('Lab source must have no model fallbacks')
    provider = providers['ollama']
    provider['baseUrl'] = endpoint.rstrip('/')
    provider['models'] = [openclaw_entry(profile.tag)]
    primary['primary'] = 'ollama/' + profile.tag
    return cfg
