import re
from collections.abc import Mapping
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from hcl2.api import parses
from lark import Token, Tree
from lark.exceptions import UnexpectedInput
from pydantic import BaseModel, ConfigDict

from archmorph.graph import Connection, Evidence, Graph, Node

router = APIRouter()


class CaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    files: dict[str, str]


class CaptureError(ValueError):
    pass


def _validate_files(files: Mapping[str, str]) -> None:
    if len(files) > 50:
        raise CaptureError("At most 50 Terraform files are allowed")
    total = 0
    for name, text in files.items():
        if (
            not isinstance(name, str)
            or not name.endswith(".tf")
            or "\\" in name
            or ":" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
            or any(ord(char) < 32 or ord(char) == 127 for char in name)
        ):
            raise CaptureError("File names must be plain relative .tf paths")
        if not isinstance(text, str):
            raise CaptureError(f"{name}:1: Terraform content must be text")
        try:
            total += len(text.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise CaptureError(f"{name}:1: Invalid Unicode in Terraform content") from exc
        if total > 1_000_000:
            raise CaptureError("Terraform files must total at most 1 MB")


_CODE_TOKEN = re.compile(r'#|//|/\*|"|\{|\}|<<-?([a-zA-Z][a-zA-Z0-9._-]+)')
_STRING_TOKEN = re.compile(r'\\[\s\S]|"|\$\$\{|\$\{')
_BLANK_RUN = re.compile(r"\n[^\S\n]*\n\s*")
_BLANK_RUN_BUDGET = 10_000_000
_EMPTY_SCAN_BUDGET = 10_000_000
_MARKER_LIMIT = 200


def _check_heredocs(text: str, filename: str, first_line: int = 1) -> None:
    """Refuse heredocs that would make the parser's heredoc pattern slow, in linear time."""
    position = 0
    line = first_line
    line_position = 0
    depth = 0
    interpolations: list[int] = []
    in_string = False
    cost = 0
    scanned = 0
    while True:
        if in_string:
            match = _STRING_TOKEN.search(text, position)
            if match is None:
                return
            piece = match.group()
            position = match.end()
            if piece == '"':
                in_string = False
            elif piece == "$${":
                position = text.find("}", position) + 1
                if position == 0:
                    return
            elif piece == "${":
                interpolations.append(depth)
                in_string = False
            continue
        match = _CODE_TOKEN.search(text, position)
        if match is None:
            return
        piece = match.group()
        position = match.end()
        if piece in ("#", "//"):
            position = text.find("\n", position)
            if position < 0:
                return
        elif piece == "/*":
            position = text.find("*/", position) + 2
            if position == 1:
                return
        elif piece == '"':
            in_string = True
        elif piece == "{":
            depth += 1
        elif piece == "}":
            if interpolations and interpolations[-1] == depth:
                interpolations.pop()
                in_string = True
            else:
                depth -= 1
        else:
            marker = match.group(1)
            line += text.count("\n", line_position, match.start())
            line_position = match.start()
            if len(marker) > _MARKER_LIMIT:
                raise CaptureError(
                    f"{filename}:{line}: Heredoc marker is longer than {_MARKER_LIMIT} characters"
                )
            closing_line = re.compile(r"\n[^\S\n]*" + re.escape(marker) + r"\n")
            closing = closing_line.search(text, position)
            if closing is None:
                raise CaptureError(f"{filename}:{line}: Heredoc {marker[:40]} is never closed")
            scan_end = closing.start()
            if scan_end == position:
                # The pattern's optional newline first takes the closing line's own newline,
                # so the parser looks for a later closing line before it settles for this one.
                later = closing_line.search(text, position + 1)
                if later is None:
                    scan_end = len(text)
                    scanned += scan_end - position
                    if scanned > _EMPTY_SCAN_BUDGET:
                        raise CaptureError(f"{filename}:{line}: Too many empty heredocs")
                else:
                    closing = later
                    scan_end = later.start()
            for run in _BLANK_RUN.finditer(text, position, scan_end):
                if run.end() != closing.start():
                    cost += run.group().count("\n") * len(run.group())
            if cost > _BLANK_RUN_BUDGET:
                raise CaptureError(f"{filename}:{line}: Heredoc has too many blank lines")
            position = closing.end()


def _children(tree: Tree[Any], kind: str) -> list[Tree[Any]]:
    return [child for child in tree.children if isinstance(child, Tree) and child.data == kind]


def _identifier(tree: Tree[Any]) -> str:
    return str(tree.children[0])


def _literal_string(tree: Tree[Any]) -> str | None:
    if tree.data == "expr_term" and len(tree.children) == 1 and isinstance(tree.children[0], Tree):
        tree = tree.children[0]
    if tree.data in ("heredoc_template", "heredoc_template_trim"):
        lines = str(tree.children[0]).splitlines(keepends=True)[1:-1]
        if tree.data == "heredoc_template_trim":
            indent = min(
                (len(line) - len(line.lstrip(" \t")) for line in lines if line.strip()), default=0
            )
            lines = [line[min(indent, len(line) - len(line.lstrip(" \t"))) :] for line in lines]
        raw = "".join(lines)
        if "${" in raw.replace("$${", "") or "%{" in raw.replace("%%{", ""):
            return None
        return raw.replace("$${", "${").replace("%%{", "%{")
    if tree.data != "string":
        return None
    parts = _children(tree, "string_part")
    if any(len(part.children) != 1 or not isinstance(part.children[0], Token) for part in parts):
        return None
    raw = "".join(str(part.children[0]) for part in parts)
    result: list[str] = []
    index = 0
    escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
    while index < len(raw):
        if raw[index : index + 3] in ("$${", "%%{"):
            result.append(raw[index : index + 3][1:])
            index += 3
        elif raw[index : index + 2] in ("${", "%{"):
            return None
        elif raw[index] == "\\":
            index += 1
            if index >= len(raw):
                return None
            escape = raw[index]
            if escape in escapes:
                result.append(escapes[escape])
            elif escape in ("u", "U"):
                length = 4 if escape == "u" else 8
                digits = raw[index + 1 : index + 1 + length]
                if len(digits) != length or any(
                    char not in "0123456789abcdefABCDEF" for char in digits
                ):
                    return None
                codepoint = int(digits, 16)
                if codepoint > 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
                    return None
                result.append(chr(codepoint))
                index += length
            else:
                return None
            index += 1
        else:
            result.append(raw[index])
            index += 1
    return "".join(result)


def _literal_zone_values(tree: Tree[Any]) -> tuple[list[str], bool, bool]:
    if tree.data == "expr_term" and len(tree.children) == 1 and isinstance(tree.children[0], Tree):
        tree = tree.children[0]
    if tree.data == "tuple":
        values: list[str] = []
        not_literal = False
        blank = False
        for child in tree.children:
            if not isinstance(child, Tree):
                not_literal = True
                continue
            if child.data == "new_line_or_comment":
                continue
            value, invalid, child_blank = _literal_zone_values(child)
            values.extend(value)
            not_literal = not_literal or invalid
            blank = blank or child_blank
        return values, not_literal, blank
    string_value = _literal_string(tree)
    if string_value is not None:
        return ([string_value], False, False) if string_value.strip() else ([], False, True)
    if tree.data == "int_lit" and len(tree.children) == 1:
        return [str(tree.children[0])], False, False
    return [], True, False


def _attributes(body: Tree[Any]) -> dict[str, Tree[Any]]:
    return {
        _identifier(_children(attr, "identifier")[0]): attr for attr in _children(body, "attribute")
    }


def _value(attribute: Tree[Any]) -> Tree[Any]:
    return next(child for child in attribute.children[1:] if isinstance(child, Tree))


def _address(tree: Tree[Any]) -> tuple[str, str] | None:
    if tree.data != "get_attr_expr_term":
        return None
    exprs = _children(tree, "expr_term")
    attrs = _children(tree, "get_attr")
    if len(exprs) != 1 or len(attrs) != 1:
        return None
    base = _children(exprs[0], "identifier")
    names = _children(attrs[0], "identifier")
    if len(base) != 1 or len(names) != 1:
        return None
    return _identifier(base[0]), _identifier(names[0])


def _single(tree: Tree[Any]) -> Tree[Any]:
    """Unwrap expr_term and parentheses around one expression."""
    while tree.data == "expr_term":
        inner = [
            child
            for child in tree.children
            if isinstance(child, Tree) and child.data != "new_line_or_comment"
        ]
        if len(inner) != 1:
            break
        tree = inner[0]
    return tree


def _migration_setting(kind: str, attrs: dict[str, Tree[Any]]) -> str:
    if kind in {"aws_lb", "aws_alb"} and "load_balancer_type" in attrs:
        lb_type = _literal_string(_single(_value(attrs["load_balancer_type"])))
        if lb_type in {"application", "network", "gateway"}:
            return f"; Terraform load_balancer_type={lb_type}"
    if kind == "google_compute_backend_service" and "enable_cdn" in attrs:
        value = _single(_value(attrs["enable_cdn"]))
        if value.data == "identifier" and (enabled := _identifier(value)) in {"true", "false"}:
            return f"; Terraform enable_cdn={enabled}"
    engine_attr = {
        "aws_db_instance": "engine",
        "aws_rds_cluster": "engine",
        "google_sql_database_instance": "database_version",
    }.get(kind)
    if engine_attr is not None and engine_attr in attrs:
        engine = _literal_string(_single(_value(attrs[engine_attr])))
        if engine:
            is_postgres = (
                engine.startswith("POSTGRES_")
                if engine_attr == "database_version"
                else engine in {"postgres", "aurora-postgresql"}
            )
            return "; Terraform engine=" + ("postgresql" if is_postgres else "non-postgresql")
    return ""


def _number_key(tree: Tree[Any]) -> str | None:
    """Return the map key Terraform uses for an integer literal."""
    if tree.data != "int_lit" or not all(isinstance(child, Token) for child in tree.children):
        return None
    try:
        return str(int("".join(str(child) for child in tree.children)))
    except ValueError:
        return None


_TRAVERSALS = (
    "get_attr_expr_term",
    "index_expr_term",
    "attr_splat_expr_term",
    "full_splat_expr_term",
)


def _local_target(step: Tree[Any], outer: Tree[Any] | None, more: bool) -> str | None:
    """Return how the traversal step local.NAME reads the local.

    The target is local.NAME, local.NAME[key] for one literal key, local.NAME.*[key] when
    more traversal follows the key, or local.NAME.* when the key is unknown.
    """
    name = _get_attr_name(step)
    if name is None:
        return None
    if outer is None:
        return f"local.{name}"
    key: str | None = None
    if outer.data == "get_attr_expr_term":
        key = _get_attr_name(outer)
    elif outer.data == "index_expr_term":
        expressions = [
            _single(child)
            for child in _children(outer, "index")[0].children
            if isinstance(child, Tree) and child.data != "new_line_or_comment"
        ]
        if len(expressions) == 1:
            key = _literal_string(expressions[0])
            if key is None:
                key = _number_key(expressions[0])
    if key is None:
        return f"local.{name}.*"
    if not more:
        return f"local.{name}[{key}]"
    return f"local.{name}.*[{key}]"


def _uncertain_local(target: str) -> str:
    """Mark a local as not followed fully, because more traversal is applied to its value."""
    if not target.startswith("local."):
        return target
    name, mode, key = _local_parts(target)
    return f"local.{name}.*[{key}]" if mode in ("key", "partial") else f"local.{name}.*"


def _get_attr_name(step: Tree[Any]) -> str | None:
    if step.data != "get_attr_expr_term":
        return None
    names = [_children(attr, "identifier") for attr in _children(step, "get_attr")]
    if len(names) != 1 or len(names[0]) != 1:
        return None
    return _identifier(names[0][0])


def _plain_map(value: Tree[Any]) -> dict[str, Tree[Any]] | None:
    tree = _single(value)
    if tree.data != "object":
        return None
    elements: dict[str, Tree[Any]] = {}
    for element in _children(tree, "object_elem"):
        key_tree = _children(element, "object_elem_key")[0]
        keys = [child for child in key_tree.children if isinstance(child, Tree)]
        key: str | None = None
        if len(keys) == 1 and keys[0].data == "identifier":
            key = _identifier(keys[0])
        elif len(keys) == 1 and keys[0].data == "int_lit":
            key = _number_key(keys[0])
        elif len(keys) == 1:
            key = _literal_string(keys[0])
        if key is None or key in elements:
            return None
        elements[key] = [child for child in element.children if isinstance(child, Tree)][-1]
    return elements


def _reference_lines(
    tree: Tree[Any], filename: str, bound: frozenset[str] = frozenset(), line_offset: int = 0
) -> list[tuple[str, int]]:
    references: list[tuple[str, int]] = []
    if tree.data == "block" and _children(tree, "identifier"):
        identifiers = _children(tree, "identifier")
        if _identifier(identifiers[0]) == "dynamic":
            body = _children(tree, "body")[0]
            attrs = _attributes(body)
            label = next(
                (
                    child
                    for child in tree.children
                    if child is not identifiers[0]
                    and isinstance(child, Tree)
                    and child.data in ("identifier", "string")
                ),
                None,
            )
            iterator = attrs.get("iterator")
            iterator_names = (
                _children(_value(iterator), "identifier") if iterator is not None else []
            )
            binding = (
                _identifier(iterator_names[0])
                if len(iterator_names) == 1
                else (
                    _identifier(label)
                    if label is not None and label.data == "identifier"
                    else _literal_string(label)
                    if label is not None
                    else None
                )
            )
            local = bound | ({binding} if binding else frozenset())
            for attribute in _children(body, "attribute"):
                name = _identifier(_children(attribute, "identifier")[0])
                references.extend(
                    _reference_lines(
                        attribute,
                        filename,
                        bound if name == "for_each" else local,
                        line_offset,
                    )
                )
            for nested in _children(body, "block"):
                references.extend(_reference_lines(nested, filename, local, line_offset))
            return references
    if tree.data in ("for_tuple_expr", "for_object_expr"):
        intro = next(iter(_children(tree, "for_intro")), None)
        bindings = (
            frozenset(_identifier(identifier) for identifier in _children(intro, "identifier"))
            if intro is not None
            else frozenset()
        )
        for child in tree.children:
            if not isinstance(child, Tree):
                continue
            if child is intro:
                for expression in child.children:
                    if isinstance(expression, Tree):
                        references.extend(
                            _reference_lines(expression, filename, bound, line_offset)
                        )
            else:
                references.extend(_reference_lines(child, filename, bound | bindings, line_offset))
        return references
    if tree.data in _TRAVERSALS:
        return _traversal_lines(tree, filename, bound, line_offset)
    if tree.data == "string":
        stack: list[dict[str, Any]] = []
        for part in _children(tree, "string_part"):
            if len(part.children) == 1 and isinstance(part.children[0], Token):
                references.extend(
                    _scan_template_text(
                        str(part.children[0]),
                        filename,
                        line_offset + part.meta.line,
                        stack,
                        False,
                        bound,
                    )
                )
            else:
                local = bound | frozenset(
                    name
                    for directive in stack
                    if directive["kind"] == "for"
                    for name in directive["bindings"]
                )
                for child in part.children:
                    if isinstance(child, Tree):
                        references.extend(_reference_lines(child, filename, local, line_offset))
        _finish_template(stack, filename)
        return references
    if tree.data in ("heredoc_template", "heredoc_template_trim"):
        stack = []
        references.extend(
            _scan_template_text(
                str(tree.children[0]), filename, line_offset + tree.meta.line, stack, True, bound
            )
        )
        _finish_template(stack, filename)
        return references
    for child in tree.children:
        if isinstance(child, Tree):
            references.extend(_reference_lines(child, filename, bound, line_offset))
    return references


def _traversal_lines(
    tree: Tree[Any],
    filename: str,
    bound: frozenset[str],
    line_offset: int,
    outer: Tree[Any] | None = None,
    more: bool = False,
) -> list[tuple[str, int]]:
    """Return the references in a traversal step, visiting each step once.

    outer is the step applied to the value of tree, and more tells if further steps follow it.
    """
    references = _base_lines(
        _children(tree, "expr_term")[0], tree, outer, more, filename, bound, line_offset
    )
    for child in tree.children:
        if isinstance(child, Tree) and child.data != "expr_term":
            references.extend(_reference_lines(child, filename, bound, line_offset))
    return references


def _base_lines(
    base: Tree[Any],
    step: Tree[Any],
    outer: Tree[Any] | None,
    more: bool,
    filename: str,
    bound: frozenset[str],
    line_offset: int,
) -> list[tuple[str, int]]:
    """Return the references in the expression the traversal step is applied to."""
    base = _single(base)
    if base.data in _TRAVERSALS:
        return _traversal_lines(base, filename, bound, line_offset, step, more or outer is not None)
    if base.data == "identifier" and _identifier(base) == "local" and "local" not in bound:
        target = _local_target(step, outer, more)
        return [] if target is None else [(target, line_offset + base.meta.line)]
    if base.data == "identifier":
        parts = _address(step)
        if parts is None or parts[0] in bound:
            return []
        return [(".".join(parts), line_offset + step.meta.line)]
    return [
        (_uncertain_local(target), line)
        for target, line in _reference_lines(base, filename, bound, line_offset)
    ]


def _template_close(text: str, position: int, filename: str, line: int) -> int:
    depth = 1
    quoted = False
    escaped = False
    line_comment = False
    block_comment = False
    while position < len(text):
        char = text[position]
        following = text[position + 1 : position + 2]
        if line_comment:
            if char == "\n":
                line_comment = False
        elif block_comment:
            if char == "*" and following == "/":
                block_comment = False
                position += 1
        elif quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == "/" and following == "*":
            block_comment = True
            position += 1
        elif char == "/" and following == "/":
            line_comment = True
            position += 1
        elif char == "#":
            line_comment = True
        elif char == '"':
            quoted = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return position
        position += 1
    raise CaptureError(f"{filename}:{line}: Invalid Terraform template")


def _template_expression(
    expression: str,
    filename: str,
    line: int,
    bound: frozenset[str],
    for_directive: bool = False,
) -> tuple[list[tuple[str, int]], frozenset[str]]:
    leading = len(expression) - len(expression.lstrip())
    line_offset = line + expression[:leading].count("\n") - 1
    expression = expression.strip()
    source = f"value = [for {expression}: 0]\n" if for_directive else f"value = {expression}\n"
    _check_heredocs(source, filename, line_offset + 1)
    try:
        parsed = parses(source)
    except UnexpectedInput as exc:
        raise CaptureError(f"{filename}:{line}: Invalid Terraform template expression") from exc
    bodies = _children(parsed, "body")
    if (
        len(bodies) != 1
        or len(_children(bodies[0], "attribute")) != 1
        or _children(bodies[0], "block")
    ):
        raise CaptureError(f"{filename}:{line}: Invalid Terraform template expression")
    attributes = _children(bodies[0], "attribute")
    if _identifier(_children(attributes[0], "identifier")[0]) != "value":
        raise CaptureError(f"{filename}:{line}: Invalid Terraform template expression")
    bindings: frozenset[str] = frozenset()
    if for_directive:
        loops = list(parsed.find_data("for_tuple_expr"))
        for loop in reversed(loops):
            intro = next(iter(_children(loop, "for_intro")), None)
            if intro is not None:
                bindings = frozenset(
                    _identifier(identifier) for identifier in _children(intro, "identifier")
                )
                break
    return _reference_lines(parsed, filename, bound, line_offset), bindings


_MAX_TEMPLATE_DEPTH = 100


def _finish_template(stack: list[dict[str, Any]], filename: str) -> None:
    if stack:
        raise CaptureError(f"{filename}:{stack[-1]['line']}: Unclosed Terraform template directive")


def _scan_template_text(
    text: str,
    filename: str,
    start_line: int,
    stack: list[dict[str, Any]],
    finish: bool,
    bound: frozenset[str] = frozenset(),
) -> list[tuple[str, int]]:
    references: list[tuple[str, int]] = []
    position = 0
    line = start_line
    line_position = 0
    while position < len(text) - 1:
        marker = text[position : position + 2]
        if marker not in ("${", "%{"):
            position += 1
            continue
        if position and text[position - 1] == marker[0]:
            position += 2
            continue
        start = position
        position += 2
        line += text.count("\n", line_position, start)
        line_position = start
        close = _template_close(text, position, filename, line)
        raw_expression = text[position:close]
        if raw_expression.startswith("~"):
            raw_expression = raw_expression[1:]
        if raw_expression.endswith("~"):
            raw_expression = raw_expression[:-1]
        position = close + 1
        if marker == "%{":
            active = bound | frozenset(
                name
                for directive in stack
                if directive["kind"] == "for"
                for name in directive["bindings"]
            )
            leading = len(raw_expression) - len(raw_expression.lstrip())
            command = raw_expression[leading:].split(None, 1)
            keyword = command[0] if command else ""
            if keyword in ("if", "for") and len(stack) >= _MAX_TEMPLATE_DEPTH:
                raise CaptureError(f"{filename}:{line}: Terraform template nesting is too deep")
            if keyword == "if" and len(command) == 2:
                body_start = leading + raw_expression[leading:].index(keyword) + len(keyword)
                while body_start < len(raw_expression) and raw_expression[body_start].isspace():
                    body_start += 1
                expression_line = line + raw_expression[:body_start].count("\n")
                refs, _ = _template_expression(
                    raw_expression[body_start:], filename, expression_line, active
                )
                references.extend(refs)
                stack.append({"kind": "if", "line": line, "else": False, "bindings": ()})
            elif keyword == "for" and len(command) == 2:
                body_start = leading + raw_expression[leading:].index(keyword) + len(keyword)
                while body_start < len(raw_expression) and raw_expression[body_start].isspace():
                    body_start += 1
                expression_line = line + raw_expression[:body_start].count("\n")
                refs, bindings = _template_expression(
                    raw_expression[body_start:],
                    filename,
                    expression_line,
                    active,
                    for_directive=True,
                )
                references.extend(refs)
                stack.append({"kind": "for", "line": line, "else": False, "bindings": bindings})
            elif raw_expression.strip() == "else":
                if not stack or stack[-1]["kind"] != "if" or stack[-1]["else"]:
                    raise CaptureError(f"{filename}:{line}: Unmatched Terraform template directive")
                stack[-1]["else"] = True
            elif raw_expression.strip() in ("endif", "endfor"):
                expected = "if" if raw_expression.strip() == "endif" else "for"
                if not stack or stack[-1]["kind"] != expected:
                    raise CaptureError(f"{filename}:{line}: Unmatched Terraform template directive")
                stack.pop()
            else:
                raise CaptureError(f"{filename}:{line}: Invalid Terraform template directive")
        else:
            refs, _ = _template_expression(
                raw_expression,
                filename,
                line,
                bound
                | frozenset(
                    name
                    for directive in stack
                    if directive["kind"] == "for"
                    for name in directive["bindings"]
                ),
            )
            references.extend(refs)
    if finish:
        _finish_template(stack, filename)
    return references


_LOCAL_LINK_BUDGET = 100_000


def _local_parts(
    target: str,
) -> tuple[str, Literal["whole", "key", "partial", "unknown"], str]:
    rest = target.removeprefix("local.")
    name = re.split(r"[.\[]", rest, maxsplit=1)[0]
    tail = rest[len(name) :]
    if not tail:
        return name, "whole", ""
    if tail == ".*":
        return name, "unknown", ""
    if tail.startswith(".*["):
        return name, "partial", tail[3:-1]
    return name, "key", tail[1:-1]


def _components(graph: dict[str, list[str]]) -> list[list[str]]:
    """Strongly connected components, dependencies first, without recursion."""
    order: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    result: list[list[str]] = []
    for root in graph:
        if root in order:
            continue
        order[root] = low[root] = len(order)
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(graph[root]))]
        while work:
            node, children = work[-1]
            for child in children:
                if child not in order:
                    order[child] = low[child] = len(order)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(graph[child])))
                    break
                if child in on_stack:
                    low[node] = min(low[node], order[child])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == order[node]:
                    component: list[str] = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    result.append(component)
    return result


class _Locals:
    """Resources reached through the locals of one folder. Values map to True when inferred."""

    def __init__(
        self,
        definitions: dict[str, tuple[str, Tree[Any]]],
        resources: set[str],
        warnings: list[str],
        budget: list[int],
    ) -> None:
        self.definitions = definitions
        self.resources = resources
        self.warnings = warnings
        self.budget = budget
        self.reported: set[str] = set()
        self.whole: dict[str, dict[str, bool]] = {}
        self.inferred: dict[tuple[str, str | None], dict[str, bool]] = {}
        self.elements: dict[str, dict[str, dict[str, bool]] | None] = {}
        references: dict[str, dict[str | None, list[tuple[str, int]]]] = {}
        graph: dict[str, list[str]] = {}
        for name, (filename, attribute) in definitions.items():
            value = _value(attribute)
            elements = _plain_map(value)
            try:
                if elements is None:
                    references[name] = {None: _reference_lines(value, filename)}
                else:
                    references[name] = {
                        key: _reference_lines(element, filename)
                        for key, element in elements.items()
                    }
            except RecursionError as exc:
                raise CaptureError(f"{filename}:1: Terraform nesting is too deep") from exc
            graph[name] = [
                _local_parts(target)[0]
                for refs in references[name].values()
                for target, _ in refs
                if target.startswith("local.") and _local_parts(target)[0] in definitions
            ]
        for component in _components(graph):
            if len(component) > 1 or component[0] in graph[component[0]]:
                first = min(
                    component,
                    key=lambda name: (definitions[name][0], definitions[name][1].meta.line),
                )
                filename, attribute = definitions[first]
                self._warn(f"{filename}:{attribute.meta.line}: local.{first} is circular")
                for name in component:
                    self.whole[name] = {}
                    self.elements[name] = None
                continue
            name = component[0]
            filename, attribute = definitions[name]
            location = f"{filename}:{attribute.meta.line}"
            parts = {
                key: self._merge(
                    [self.follow(filename, target, line) for target, line in refs], location
                )
                for key, refs in references[name].items()
            }
            if None in parts:
                self.elements[name] = None
                self.whole[name] = parts[None]
            else:
                self.elements[name] = {str(key): part for key, part in parts.items()}
                self.whole[name] = self._merge(list(parts.values()), location)

    def _warn(self, message: str) -> None:
        if message not in self.reported:
            self.reported.add(message)
            self.warnings.append(message)

    def charge(self, cost: int, location: str) -> None:
        self.budget[0] -= cost
        if self.budget[0] < 0:
            raise CaptureError(f"{location}: Too many links through locals")

    def _merge(self, parts: list[dict[str, bool]], location: str) -> dict[str, bool]:
        parts = [part for part in parts if part]
        if len(parts) == 1:
            return parts[0]
        merged: dict[str, bool] = {}
        for part in parts:
            self.charge(len(part), location)
            for target, inferred in part.items():
                merged[target] = merged.get(target, True) and inferred
        return merged

    def follow(self, filename: str, target: str, line: int) -> dict[str, bool]:
        location = f"{filename}:{line}"
        if not target.startswith("local."):
            return {target: False} if target in self.resources else {}
        name, mode, key = _local_parts(target)
        if name not in self.definitions:
            self._warn(f"{location}: local.{name} is not defined")
            return {}
        elements = self.elements[name]
        if mode == "whole":
            return self.whole[name]
        part = self.whole[name]
        if mode in ("key", "partial") and elements is not None:
            if key not in elements:
                self._warn(f"{location}: local.{name} has no key {key}")
                return {}
            if mode == "key":
                return elements[key]
            part = elements[key]
        cache_key = (name, key if mode == "partial" and elements is not None else None)
        if cache_key not in self.inferred:
            self.charge(len(part), location)
            self.inferred[cache_key] = dict.fromkeys(part, True)
        return self.inferred[cache_key]

    def defined_at(self, name: str) -> str:
        filename, attribute = self.definitions[name]
        return f"{filename}:{attribute.meta.line}"


def _provider(kind: str) -> Literal["aws", "azure", "gcp", "other"]:
    if kind.startswith("aws_"):
        return "aws"
    if kind.startswith(("azurerm_", "azapi_")):
        return "azure"
    if kind.startswith("google_"):
        return "gcp"
    return "other"


def _capture(files: Mapping[str, str]) -> tuple[Graph, list[str]]:
    _validate_files(files)
    blocks: list[tuple[str, Tree[Any]]] = []
    for filename, text in sorted(files.items()):
        normalized = text.replace("\r\n", "\n") + "\n"
        _check_heredocs(normalized, filename)
        try:
            parsed = parses(normalized)
            _reference_lines(parsed, filename)
        except UnexpectedInput as exc:
            raise CaptureError(f"{filename}:{exc.line or 1}: Invalid Terraform syntax") from exc
        except RecursionError as exc:
            raise CaptureError(f"{filename}:1: Terraform nesting is too deep") from exc
        for parsed_body in parsed.find_data("body"):
            attributes: set[str] = set()
            for attribute in _children(parsed_body, "attribute"):
                name = _identifier(_children(attribute, "identifier")[0])
                if name in attributes:
                    raise CaptureError(
                        f"{filename}:{attribute.meta.line}: Duplicate attribute {name}"
                    )
                attributes.add(name)
        bodies = _children(parsed, "body")
        if bodies:
            blocks.extend((filename, block) for block in _children(bodies[0], "block"))

    warnings: list[str] = []
    providers: dict[tuple[str, str], str | None] = {}
    resources: list[tuple[str, Tree[Any], str, str, Tree[Any]]] = []
    seen: set[str] = set()
    local_definitions: dict[str, dict[str, tuple[str, Tree[Any]]]] = {}
    for filename, block in blocks:
        block_type = _identifier(_children(block, "identifier")[0])
        labels = [
            _identifier(label) if label.data == "identifier" else _literal_string(label)
            for label in block.children[1:]
            if isinstance(label, Tree) and label.data in ("identifier", "string")
        ]
        body = _children(block, "body")[0]
        location = f"{filename}:{block.meta.line}"
        if block_type in ("module", "data"):
            warnings.append(f"{location}: {block_type} block was not expanded")
        elif block_type == "locals":
            folder = filename.rsplit("/", 1)[0] if "/" in filename else ""
            definitions = local_definitions.setdefault(folder, {})
            for attribute in _children(body, "attribute"):
                local_name = _identifier(_children(attribute, "identifier")[0])
                if local_name in definitions:
                    raise CaptureError(
                        f"{filename}:{attribute.meta.line}: Duplicate local {local_name}"
                    )
                definitions[local_name] = (filename, attribute)
        elif block_type == "provider":
            if len(labels) != 1 or labels[0] is None:
                raise CaptureError(f"{location}: Invalid provider block")
            attrs = _attributes(body)
            alias = _literal_string(_value(attrs["alias"])) if "alias" in attrs else ""
            region = next(
                (
                    _literal_string(_value(attrs[key]))
                    for key in ("region", "location")
                    if key in attrs
                ),
                None,
            )
            if alias is not None:
                if (labels[0], alias) in providers:
                    raise CaptureError(f"{location}: Duplicate provider {labels[0]}.{alias}")
                providers[(labels[0], alias)] = region
        elif block_type == "resource":
            if (
                len(labels) != 2
                or not labels[0]
                or not labels[1]
                or not labels[0].replace("-", "_").isidentifier()
                or not labels[1].replace("-", "_").isidentifier()
            ):
                raise CaptureError(f"{location}: Invalid resource block")
            kind, name = labels[0], labels[1]
            if kind is None or name is None:
                raise CaptureError(f"{location}: Invalid resource block")
            address = f"{kind}.{name}"
            if address in seen:
                raise CaptureError(f"{location}: Duplicate resource {address}")
            seen.add(address)
            resources.append((filename, block, kind, name, body))

    budget = [_LOCAL_LINK_BUDGET]
    folder_locals = {
        folder: _Locals(definitions, seen, warnings, budget)
        for folder, definitions in sorted(local_definitions.items())
    }
    nodes: list[Node] = []
    connections: dict[tuple[str, str], Connection] = {}
    ranks: dict[tuple[str, str], tuple[int, int]] = {}
    for filename, block, kind, name, body in resources:
        address = f"{kind}.{name}"
        attrs = _attributes(body)
        for key in ("count", "for_each"):
            if key in attrs:
                warnings.append(f"{filename}:{attrs[key].meta.line}: {key} was not expanded")
        prefix = kind.split("_", 1)[0]
        provider_key = (prefix, "")
        if "provider" in attrs:
            value = _value(attrs["provider"])
            provider_refs = list(value.find_data("get_attr_expr_term"))
            selected = _address(provider_refs[0]) if provider_refs else None
            identifiers = _children(value, "identifier")
            if selected is not None:
                provider_key = selected
            elif len(identifiers) == 1:
                provider_key = (_identifier(identifiers[0]), "")
            else:
                provider_key = ("", "")
        region = next(
            (_literal_string(_value(attrs[key])) for key in ("region", "location") if key in attrs),
            providers.get(provider_key),
        )
        zones: list[str] = []
        incomplete_zone_list = False
        for key in ("availability_zone", "availability_zones", "zone", "zones"):
            if key in attrs:
                value = _value(attrs[key])
                values, not_literal, blank = _literal_zone_values(value)
                zones.extend(values)
                if value.data == "expr_term" and len(value.children) == 1:
                    value = value.children[0] if isinstance(value.children[0], Tree) else value
                if value.data == "tuple" and not_literal:
                    incomplete_zone_list = True
                if not_literal or blank:
                    warnings.append(f"{filename}:{attrs[key].meta.line}: {key} was not expanded")
        nodes.append(
            Node(
                id=address,
                name=name,
                kind=kind,
                provider=_provider(kind),
                region=region,
                zones=[] if incomplete_zone_list else zones,
                evidence=Evidence(
                    source=f"{filename}:{block.meta.line}{_migration_setting(kind, attrs)}",
                    status="observed",
                ),
            )
        )
        for attr in _children(body, "attribute") + _children(body, "block"):
            if (
                attr.data == "attribute"
                and _identifier(_children(attr, "identifier")[0]) == "provider"
            ):
                continue
            try:
                references = _reference_lines(attr, filename)
            except RecursionError as exc:
                raise CaptureError(f"{filename}:1: Terraform nesting is too deep") from exc
            folder = filename.rsplit("/", 1)[0] if "/" in filename else ""
            for reference, line in references:
                if reference.startswith("local."):
                    local_name = _local_parts(reference)[0]
                    if folder not in folder_locals:
                        folder_locals[folder] = _Locals({}, seen, warnings, budget)
                    resolver = folder_locals[folder]
                    reached = resolver.follow(filename, reference, line)
                    if reached:
                        resolver.charge(len(reached), f"{filename}:{line}")
                    found = [
                        (
                            target,
                            2 if inferred else 1,
                            f"{filename}:{line} via local.{local_name} at "
                            f"{resolver.defined_at(local_name)}",
                        )
                        for target, inferred in reached.items()
                    ]
                elif reference.split(".", 1)[0] in ("var", "data", "module") or (
                    reference not in seen
                ):
                    continue
                else:
                    found = [(reference, 0, f"{filename}:{line}")]
                for target, rank, source in found:
                    edge_key = (address, target)
                    if edge_key not in connections or (rank, line) < ranks[edge_key]:
                        ranks[edge_key] = (rank, line)
                        connections[edge_key] = Connection(
                            id=f"{address} -> {target}",
                            source=address,
                            target=target,
                            evidence=Evidence(
                                source=source, status="inferred" if rank == 2 else "observed"
                            ),
                        )

    graph = Graph(nodes=nodes, connections=[connections[key] for key in sorted(connections)])
    return graph, warnings


def capture_terraform(files: Mapping[str, str]) -> Graph:
    return _capture(files)[0]


def capture_terraform_with_warnings(files: Mapping[str, str]) -> tuple[Graph, list[str]]:
    return _capture(files)


@router.post("/api/capture/terraform")
def capture_terraform_endpoint(request: CaptureRequest) -> dict[str, Any]:
    try:
        graph, warnings = capture_terraform_with_warnings(request.files)
    except CaptureError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**graph.model_dump(), "warnings": warnings}
