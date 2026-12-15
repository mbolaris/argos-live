"""OpenClaw-versioned Skill Workshop policy for private Argos profiles."""
import re


PLUGIN_POLICY_SINCE = (2026, 12, 1)


def _version_tuple(host_version):
    if not isinstance(host_version, str):
        raise ValueError('OpenClaw host version is required for Workshop policy')
    match = re.fullmatch(r'(\d{4})\.(\d+)\.(\d+)', host_version)
    if not match:
        raise ValueError('OpenClaw host version is not recognized for Workshop policy')
    return tuple(int(part) for part in match.groups())


def uses_plugin_policy(host_version):
    """OpenClaw 2026.12.1 moved Workshop settings under its bundled plugin."""
    return _version_tuple(host_version) >= PLUGIN_POLICY_SINCE


def schema_id(host_version):
    return 'skill-library-tools-v1' if uses_plugin_policy(host_version) else 'skills-workshop-v1'


def apply(config, host_version):
    """Set the supported, explicit non-autonomous policy in a fresh profile."""
    if uses_plugin_policy(host_version):
        config['skills'] = {'allowBundled': [], 'load': {'watch': False}}
        denied = config.setdefault('tools', {}).setdefault('deny', [])
        for tool in ('skill_workshop', 'skill_library'):
            if tool not in denied:
                denied.append(tool)
    else:
        config['skills'] = {'allowBundled': [], 'load': {'watch': False},
                            'workshop': {'autonomous': {'mode': 'off'}}}


def is_safe(config, host_version):
    """Return whether the active OpenClaw schema explicitly disables Workshop learning."""
    if not isinstance(config, dict):
        return False
    if uses_plugin_policy(host_version):
        tools = config.get('tools')
        denied = tools.get('deny') if isinstance(tools, dict) else None
        return (isinstance(denied, list) and all(isinstance(item, str) for item in denied) and
                {'skill_workshop', 'skill_library'} <= set(denied))
    skills = config.get('skills')
    workshop = skills.get('workshop') if isinstance(skills, dict) else None
    autonomous = workshop.get('autonomous') if isinstance(workshop, dict) else None
    return isinstance(autonomous, dict) and autonomous.get('mode') == 'off'
