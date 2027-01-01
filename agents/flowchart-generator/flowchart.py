"""Turn a written process description into Mermaid flowchart source.

The generator is deterministic and offline: it reads the description clause by
clause and builds a graph from the cues the text uses. An optional model client
can be supplied instead, and whatever it returns is validated with the same
parser before anything renders it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HEADER = "flowchart TD"

# Characters that would let a label or id break out of the diagram syntax, or
# that a renderer could treat as markup.
_UNSAFE = re.compile(r'[<>"`\\]')
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

_DECISION_CUES = (
    "if ",
    "when ",
    "unless ",
    "whether ",
    "in case ",
)
_LOOP_CUES = (
    "while ",
    "until ",
    "repeat ",
    "for each ",
    "for every ",
    "as long as ",
)
_ELSE_CUES = ("otherwise", "else", "if not", "on failure", "on error")


class DiagramError(ValueError):
    """Raised when a description or a model response cannot become a diagram."""


@dataclass
class Step:
    kind: str  # "action", "decision" or "loop"
    text: str
    otherwise: str = ""


@dataclass
class Diagram:
    source: str
    steps: list[Step] = field(default_factory=list)


def _clean(text: str) -> str:
    """Reduce one clause to a label that is safe inside a Mermaid label."""
    text = _UNSAFE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .,;:-")
    if len(text) > 120:
        text = text[:117].rstrip() + "..."
    return text


def split_clauses(description: str) -> list[str]:
    """Split a description into the clauses the generator works on."""
    if not isinstance(description, str) or not description.strip():
        raise DiagramError("Describe the process in at least one sentence.")
    normalised = description.replace("\r", "\n")
    parts: list[str] = []
    for line in normalised.split("\n"):
        for piece in re.split(r"(?<=[.;!?])\s+", line):
            piece = piece.strip()
            if piece:
                parts.append(piece)
    if not parts:
        raise DiagramError("Describe the process in at least one sentence.")
    return parts


def _split_else(clause: str) -> tuple[str, str]:
    """Split an 'if ... otherwise ...' clause into its two branches."""
    lowered = clause.lower()
    for cue in _ELSE_CUES:
        index = lowered.find(cue)
        if index > 0:
            head = clause[:index]
            tail = clause[index + len(cue):]
            tail = tail.lstrip(" ,:;-")
            return head, tail
    return clause, ""


def classify(clause: str) -> Step:
    """Decide what kind of step one clause describes."""
    lowered = clause.lower().lstrip("-*0123456789. ")
    if lowered.startswith(_LOOP_CUES):
        return Step("loop", _clean(clause))
    if lowered.startswith(_DECISION_CUES):
        head, tail = _split_else(clause)
        return Step("decision", _clean(head), _clean(tail) or "stop")
    return Step("action", _clean(clause))


def _strip_else_cue(text: str) -> str:
    lowered = text.lower()
    for cue in _ELSE_CUES:
        if lowered.startswith(cue):
            return text[len(cue):].lstrip(" ,:;-")
    return text


def build_steps(description: str) -> list[Step]:
    """Classify every clause, folding an 'otherwise ...' sentence into the
    decision it belongs to instead of treating it as a step of its own."""
    steps: list[Step] = []
    for clause in split_clauses(description):
        step = classify(clause)
        if not step.text:
            continue
        if (
            step.kind == "action"
            and steps
            and steps[-1].kind == "decision"
            and steps[-1].otherwise == "stop"
            and clause.lower().lstrip("-*0123456789. ").startswith(_ELSE_CUES)
        ):
            steps[-1].otherwise = _clean(_strip_else_cue(step.text)) or "stop"
            continue
        steps.append(step)
    return steps


def render(steps: list[Step]) -> str:
    """Render classified steps as Mermaid flowchart source."""
    if not steps:
        raise DiagramError("Nothing in that description looked like a step.")

    ids = []
    for index, step in enumerate(steps, start=1):
        if step.kind == "decision":
            ids.append(f"d{index}")
        elif step.kind == "loop":
            ids.append(f"l{index}")
        else:
            ids.append(f"s{index}")

    lines = [HEADER, "    start([Start])", "    finish([Done])"]

    for index, step in enumerate(steps, start=1):
        node = ids[index - 1]
        if step.kind == "decision":
            lines.append(f'    {node}{{"{step.text}?"}}')
            lines.append(f'    alt{index}["{step.otherwise}"]')
        elif step.kind == "loop":
            lines.append(f'    {node}[/"{step.text}"/]')
        else:
            lines.append(f'    {node}["{step.text}"]')

    previous = "start"
    linked_from_previous = False
    for index, step in enumerate(steps, start=1):
        node = ids[index - 1]
        following = ids[index] if index < len(steps) else "finish"

        if step.kind == "decision":
            if not linked_from_previous:
                lines.append(f"    {previous} --> {node}")
            lines.append(f"    {node} -->|Yes| {following}")
            lines.append(f"    {node} -->|No| alt{index}")
            lines.append(f"    alt{index} --> {following}")
            previous = following
            linked_from_previous = True
            continue

        if not linked_from_previous:
            lines.append(f"    {previous} --> {node}")
        if step.kind == "loop":
            lines.append(f"    {node} -->|again| {previous if previous != 'start' else node}")
        previous = node
        linked_from_previous = False

    if previous != "finish":
        lines.append(f"    {previous} --> finish")
    return "\n".join(lines) + "\n"


def validate_mermaid(source: str) -> tuple[bool, str]:
    """Check that source is the Mermaid subset this agent emits.

    Returns (ok, message). The check is structural, not a full Mermaid parser:
    it rejects anything that could break out of the syntax or reference a node
    that was never defined.
    """
    if not isinstance(source, str) or not source.strip():
        return False, "The diagram is empty."
    if "<" in source or ">" in source.replace("-->", ""):
        return False, "The diagram contains characters that are not allowed."
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("flowchart"):
        return False, "The diagram must start with a flowchart declaration."
    if lines[0] != HEADER:
        return False, f"The diagram must use '{HEADER}'."

    defined: set[str] = set()
    referenced: set[str] = set()
    node_def = re.compile(r'^([A-Za-z][A-Za-z0-9_]*)(\(\[|\[/|\["|\{)')
    edge = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s*-->(?:\|[^|]*\|)?\s*([A-Za-z][A-Za-z0-9_]*)$")

    for line in lines[1:]:
        match = node_def.match(line)
        if match:
            node_id = match.group(1)
            if not _ID.match(node_id):
                return False, f"'{node_id}' is not a valid node id."
            defined.add(node_id)
            continue
        match = edge.match(line)
        if match:
            referenced.update(match.groups())
            continue
        return False, f"This line is not valid diagram syntax: {line}"

    if not defined:
        return False, "The diagram defines no nodes."
    missing = sorted(referenced - defined)
    if missing:
        return False, "The diagram references undefined nodes: " + ", ".join(missing)
    return True, "ok"


def generate(description: str) -> str:
    """Generate validated Mermaid source from a description."""
    source = render(build_steps(description))
    ok, message = validate_mermaid(source)
    if not ok:
        raise DiagramError(message)
    return source


def generate_with_model(description: str, client) -> str:
    """Use a model client, then validate what it returned before returning it.

    ``client`` is any callable taking the prompt and returning source text. A
    response that is not valid diagram source raises ``DiagramError`` instead of
    reaching the renderer.
    """
    prompt = (
        "Write Mermaid flowchart source for this process. Start with "
        f"'{HEADER}'. Reply with the source only.\n\n{description}"
    )
    response = client(prompt)
    ok, message = validate_mermaid(response)
    if not ok:
        raise DiagramError(f"The model did not return a usable diagram: {message}")
    return response


def export_source(source: str) -> str:
    """The text the download button hands the user."""
    ok, message = validate_mermaid(source)
    if not ok:
        raise DiagramError(message)
    return source if source.endswith("\n") else source + "\n"
