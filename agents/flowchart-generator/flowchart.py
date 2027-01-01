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

# A cue only counts as a word of its own: "elsewhere" is not an "else" branch.
_ELSE_ANYWHERE = re.compile(
    r"(?<![A-Za-z])(otherwise|else|if not|on failure|on error)(?![A-Za-z])",
    re.IGNORECASE,
)
_ELSE_AT_START = re.compile(
    r"^(otherwise|else|if not|on failure|on error)(?![A-Za-z])",
    re.IGNORECASE,
)
# "If not, ..." continues the decision before it. "If not authenticated, ..."
# states a condition of its own, so it is a decision rather than an else branch.
_BARE_IF_NOT = re.compile(r"^if\s+not\s*(?:[,;:]|$)", re.IGNORECASE)

# A branch that says one of these ends the process instead of falling through.
_STOP = "stop"
_STOP_WORDS = frozenset(
    {"stop", "halt", "end", "abort", "quit", "exit", "terminate", "give up", "do nothing"}
)


class DiagramError(ValueError):
    """Raised when a description or a model response cannot become a diagram."""


@dataclass
class Step:
    kind: str  # "action", "decision" or "loop"
    text: str
    otherwise: str = ""
    # The action a decision takes when its condition holds, for a condition
    # that carries its own action ("If not authenticated, redirect to login").
    yes: str = ""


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
    for match in _ELSE_ANYWHERE.finditer(clause):
        head = clause[: match.start()]
        if not head.strip():
            continue
        tail = clause[match.end():].lstrip(" ,:;-")
        return head, tail
    return clause, ""


def _is_stop(text: str) -> bool:
    """True when a branch says the process ends there."""
    return _clean(text).lower().rstrip(".!") in _STOP_WORDS


def _starts_with_else_cue(clause: str) -> bool:
    """True for an 'otherwise' / 'else' / 'if not' clause, whole words only."""
    return bool(_ELSE_AT_START.match(clause.lower().lstrip("-*0123456789. ")))


def _branch_action(text: str) -> str:
    """The action a decision takes when its condition holds."""
    return text.rsplit(",", 1)[-1].strip() if "," in text else ""


def classify(clause: str) -> Step:
    """Decide what kind of step one clause describes."""
    lowered = clause.lower().lstrip("-*0123456789. ")
    if _starts_with_else_cue(clause):
        stripped = clause.lstrip("-*0123456789. ")
        if lowered.startswith("if not") and not _BARE_IF_NOT.match(stripped):
            # "If not authenticated, redirect to login" carries its own
            # condition, so its action belongs to the Yes branch.
            condition, _, action = stripped.partition(",")
            return Step("decision", _clean(condition), "", _clean(action) or _STOP)
        # "Otherwise ..." and "If not, ..." belong to the decision before them,
        # so they are carried as an action and folded in by build_steps.
        return Step("action", _clean(clause))
    if lowered.startswith(_LOOP_CUES):
        return Step("loop", _clean(clause))
    if lowered.startswith(_DECISION_CUES):
        head, tail = _split_else(clause)
        return Step("decision", _clean(head), _clean(tail) or _STOP)
    return Step("action", _clean(clause))


def _strip_else_cue(text: str) -> str:
    stripped = text.lstrip("-*0123456789. ")
    match = _ELSE_AT_START.match(stripped)
    if match:
        return stripped[match.end():].lstrip(" ,:;-")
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
            and (_is_stop(steps[-1].otherwise) or not steps[-1].otherwise)
            and _starts_with_else_cue(clause)
        ):
            steps[-1].otherwise = _clean(_strip_else_cue(step.text)) or _STOP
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
            if step.yes and not _is_stop(step.yes):
                lines.append(f'    yes{index}["{step.yes}"]')
            if not _is_stop(step.otherwise) and step.otherwise:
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
            if step.yes:
                # Explicit alternatives normally rejoin at the next step.
                # Without an alternative, keep the existing guard-clause
                # interpretation unless the next step explicitly applies to both.
                shared = bool(step.otherwise) or (
                    index < len(steps) and re.match(
                        r"^(?:in (?:either|both) cases?|regardless)\b",
                        steps[index].text, re.IGNORECASE,
                    ) is not None
                )
                if _is_stop(step.yes):
                    lines.append(f"    {node} -->|Yes| finish")
                else:
                    lines.append(f"    {node} -->|Yes| yes{index}")
                    yes_to = following if shared else "finish"
                    lines.append(f"    yes{index} --> {yes_to}")
                if _is_stop(step.otherwise):
                    lines.append(f"    {node} -->|No| finish")
                elif step.otherwise:
                    lines.append(f"    {node} -->|No| alt{index}")
                    lines.append(f"    alt{index} --> {following}")
                else:
                    lines.append(f"    {node} -->|No| {following}")
                # Keep a real predecessor for a following loop's back edge.
                previous = node if following != "finish" else "finish"
                linked_from_previous = True
                continue
            # A branch that stops goes straight to the end instead of running
            # the steps written after the decision.
            yes_to = "finish" if _is_stop(_branch_action(step.text)) else following
            lines.append(f"    {node} -->|Yes| {yes_to}")
            if _is_stop(step.otherwise):
                lines.append(f"    {node} -->|No| finish")
                # The decision is still the last node a following step can
                # loop back to; only the No branch ends here.
                previous = node
                linked_from_previous = True
                continue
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


# One pattern per node shape render() emits, anchored to the whole line so a
# half-written label or trailing junk cannot slip through as a declaration.
_NODE_SHAPES = (
    re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\["([^"\\]*)"\]$'),          # s1["label"]
    re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\(\["([^"\\]*)"\]\)$'),    # id(["label"])
    re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\(\[([^\]"\\]*)\]\)$'),    # start([Start])
    re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\[/"([^"\\]*)"\/\]$'),      # l1[/"label"/]
    re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\{"([^"\\]*)"\}$'),          # d1{"label"}
)


def _node_id(line: str) -> str | None:
    """The node id when the whole line is one node declaration, else None."""
    for shape in _NODE_SHAPES:
        match = shape.match(line)
        if match:
            return match.group(1)
    return None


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
    edge = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s*-->(?:\|[^|]*\|)?\s*([A-Za-z][A-Za-z0-9_]*)$")

    for line in lines[1:]:
        node_id = _node_id(line)
        if node_id is not None:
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
