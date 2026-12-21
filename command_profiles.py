"""Per-tab shell declarations and command permissions. Restart MCP and bridges after edits.

Each profile has a shell and a list of allowed command prefixes.
None means full access. Keep the order stable: the selector numbers follow it.
"""

COMMAND_PROFILES = {
    "PANOS-readonly": {
        "shell": "panos",
        "commands": ["show", "ping", "set cli pager off"],
    },
    "PANOS-full": {
        "shell": "panos",
        "commands": None,
    },
    "IOSXE-readonly": {
        "shell": "iosxe",
        "commands": ["show", "ping", "terminal length 0"],
    },
    "IOSXE-full": {
        "shell": "iosxe",
        "commands": None,
    },
    "Linux-full": {
        "shell": "linux",
        "commands": None,
    },
    "ASA-readonly": {
        "shell": "asa",
        "commands": ["show", "packet-tracer", "terminal pager 0"],
    },
    "ASA-full": {
        "shell": "asa",
        "commands": None,
    },
    "Checkpoint-readonly": {
        "shell": "checkpoint",
        "commands": ["show", "packet-tracer", "terminal pager 0"],
    },
    "Checkpoint-full": {
        "shell": "checkpoint",
        "commands": None,
    },
}


def pager_command(shell, prompt):
    if shell == "panos" and prompt.endswith(">"):
        return "set cli pager off"
    if "(" in prompt:  # Skip Cisco configuration modes.
        return None
    if shell == "iosxe" and prompt.endswith(("#", ">")):
        return "terminal length 0"
    if shell == "asa" and prompt.endswith("#"):
        return "terminal pager 0"
    return None


def available_command_profiles():
    return list(COMMAND_PROFILES)


def device_shell_for_profile(profile):
    """Return the user's shell declaration, not an automatically detected OS."""
    if profile not in COMMAND_PROFILES:
        return None
    return COMMAND_PROFILES[profile]["shell"]
