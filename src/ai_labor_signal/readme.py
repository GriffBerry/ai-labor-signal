"""Fill the README's generated blocks from the report, so every number there comes from code.

A block sits between `<!-- report:NAME -->` and `<!-- /report:NAME -->`. Everything outside
the markers is hand-written and never touched. Running this twice gives the same file.
"""

from __future__ import annotations

import re
from typing import Any

BLOCKS = ("answer", "findings", "status")


class ReadmeError(ValueError):
    pass


def replace_block(text: str, block: str, content: str) -> str:
    pattern = re.compile(
        rf"(<!-- report:{block} -->\n)(.*?)(<!-- /report:{block} -->)", flags=re.DOTALL
    )
    if len(pattern.findall(text)) != 1:
        raise ReadmeError(f"README needs exactly one '{block}' block")
    return pattern.sub(lambda m: m.group(1) + content.rstrip("\n") + "\n" + m.group(3), text)


def render_blocks(report: dict[str, Any]) -> dict[str, str]:
    h = report["health"]
    findings = "\n".join(f"{i}. {f}" for i, f in enumerate(report["findings"], start=1))
    status = (
        f"> Data through **{h['data_through']}** · last refreshed {h['last_refreshed']} · "
        f"{h['badge']}."
    )
    if h["revisions"]:
        status += f" {h['revisions']}"
    return {"answer": f"**{report['headline']}**", "findings": findings, "status": status}


def update_readme(text: str, report: dict[str, Any]) -> str:
    for block, content in render_blocks(report).items():
        text = replace_block(text, block, content)
    return text
