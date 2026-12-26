"""The commands the pages behind the iPhone's eye can send (26 Dec): Projects, Rules, Insights and Settings are the
Mac's own pages (web/src), so their buttons are read from their source, following what each imports."""

import re
from functools import cache
from pathlib import Path

from friday.commands.all import REGISTRY

SRC = Path(__file__).parents[2] / "web" / "src"
PAGES = ("projects-v2/ProjectsV2Page.tsx", "rules/RulesPage.tsx", "insights/InsightsPage.tsx",
         "settings/SettingsPage.tsx", "breaks/BreakDialog.tsx")  # fmt: skip
# Imported for a word or a shape, not shown there; and the parts of Settings that stay on the Mac (web/src/host.ts).
NOT_THERE = (
    "api/schema.ts", "api/events.ts", "hooks/useCommand.ts", "hooks/useKeys.ts", "lib/shortcuts.ts", "now/instant.ts",
    "shell/", "plan/", "inbox/", "dialogs/", "updates/", "whatif/", "todo/", "components/todo/", "components/Fit.tsx",
    "settings/Advanced.tsx", "settings/AiConnect.tsx", "settings/Assistants.tsx", "settings/Devices.tsx",
    "settings/GoogleConnect.tsx", "settings/Integrations.tsx", "settings/LinkIntegration.tsx", "settings/Phone.tsx",
    "settings/Restore.tsx",
    "settings/Shortcuts.tsx", "settings/TokenIntegration.tsx", "settings/UpdatesSection.tsx",
)  # fmt: skip
# An icon, a kind of event, and what's asked of an AI, which the phone's pages don't offer (host.ts AI_HERE).
ALSO_WORDS = {"repeat", "shove", "ask_claude"}
IMPORTED = re.compile(r"""(?:from|import\()\s*["']([@.][^"']+)["']""")


def imported(by: Path, name: str) -> Path | None:
    at = SRC / name[2:] if name.startswith("@/") else (by.parent / name).resolve()
    return next((f for f in (at, *(at.with_name(at.name + end) for end in (".ts", ".tsx"))) if f.is_file()), None)


@cache
def commands_of_pages() -> dict[str, str]:
    """Each command one of them names, and a file that does."""
    commands = {name for name, spec in REGISTRY.items() if spec.mutates}
    found, seen, waiting = {}, set(), [SRC / page for page in PAGES]
    while waiting:
        file = waiting.pop()
        if file in seen or str(file.relative_to(SRC)).startswith(NOT_THERE):
            continue
        seen.add(file)
        text = file.read_text()
        waiting += [at for name in IMPORTED.findall(text) if (at := imported(file, name))]
        found |= {w: file.name for w in re.findall(r"[\"'](\w+)[\"']", text) if w in commands - ALSO_WORDS}
    return found
