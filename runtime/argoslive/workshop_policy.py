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
    return 'skill-workshop-plugin-v1' if uses_plugin_policy(host_version) else 'skills-workshop-v1'


def apply(config, host_version):
    """Set the supported, explicit non-autonomous policy in a fresh profile."""
    if uses_plugin_policy(host_version):
        config['skills'] = {'allowBundled': [], 'load': {'watch': False}}
        plugins = config.setdefault('plugins', {})
        plugins['deny'] = ['skill-workshop']
        plugins.setdefault('entries', {})['skill-workshop'] = {
            'enabled': False,
            'config': {'autonomous': {'mode': 'off'}},
        }
    else:
        config['skills'] = {'allowBundled': [], 'load': {'watch': False},
                            'workshop': {'autonomous': {'mode': 'off'}}}


def is_safe(config, host_version):
    """Return whether the active OpenClaw schema explicitly disables Workshop learning."""
    if not isinstance(config, dict):
        return False
    if uses_plugin_policy(host_version):
        plugins = config.get('plugins')
        entries = plugins.get('entries') if isinstance(plugins, dict) else None
        entry = entries.get('skill-workshop') if isinstance(entries, dict) else None
        if (isinstance(plugins, dict) and plugins.get('enabled') is True and
                plugins.get('deny') == ['skill-workshop'] and isinstance(entries, dict) and
                'skill-workshop' not in entries):
            return True
        # OpenClaw may remove a disabled plugin entry when it rewrites the
        # profile. The reviewed campaign profile explicitly allows only Argos.
        if entry is None:
            return (isinstance(plugins, dict) and plugins.get('enabled') is True and
                    plugins.get('allow') == ['argos-improve'] and isinstance(entries, dict) and
                    'skill-workshop' not in entries and isinstance(config.get('skills'), dict) and
                    'workshop' not in config['skills'])
        if not isinstance(entry, dict):
            return False
        entry_config = entry.get('config')
        autonomous = entry_config.get('autonomous') if isinstance(entry_config, dict) else None
        mode = autonomous.get('mode') if isinstance(autonomous, dict) else None
        return entry.get('enabled') is False or mode == 'off'
    skills = config.get('skills')
    workshop = skills.get('workshop') if isinstance(skills, dict) else None
    autonomous = workshop.get('autonomous') if isinstance(workshop, dict) else None
    return isinstance(autonomous, dict) and autonomous.get('mode') == 'off'
