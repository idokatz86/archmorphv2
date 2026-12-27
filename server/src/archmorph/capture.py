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


def _template_references(text: str, filename: str, start_line: int) -> list[tuple[str, int]]:
    references: list[tuple[str, int]] = []
    position = 0
    line_cursor = 0
    line = start_line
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
        depth = 1
        quoted = False
        escaped = False
        while position < len(text) and depth:
            char = text[position]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            position += 1
        line += text.count("\n", line_cursor, start)
        line_cursor = start
        if depth:
            raise CaptureError(f"{filename}:{line}: Invalid Terraform template")
        expression = text[start + 2 : position - 1].strip().strip("~").strip()
        if marker == "%{":
            if expression.startswith("if "):
                expression = expression[3:]
            elif expression.startswith("for "):
                expression = f"[{expression}: 0]"
            elif expression in ("else", "endif", "endfor"):
                continue
            else:
                raise CaptureError(f"{filename}:{line}: Invalid Terraform template directive")
        try:
            parsed = parses(f"value = {expression}\n")
        except UnexpectedInput as exc:
            raise CaptureError(f"{filename}:{line}: Invalid Terraform template expression") from exc
        for ref in parsed.find_data("get_attr_expr_term"):
            parts = _address(ref)
            if parts is not None:
                references.append((".".join(parts), line + ref.meta.line - 1))
    return references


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
        try:
            parsed = parses(text + "\n")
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

    nodes: list[Node] = []
    connections: dict[tuple[str, str], Connection] = {}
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
        nodes.append(
            Node(
                id=address,
                name=name,
                kind=kind,
                provider=_provider(kind),
                region=region,
                evidence=Evidence(source=f"{filename}:{block.meta.line}", status="observed"),
            )
        )
        for attr in _children(body, "attribute") + _children(body, "block"):
            if (
                attr.data == "attribute"
                and _identifier(_children(attr, "identifier")[0]) == "provider"
            ):
                continue
            references: list[tuple[str, int]] = []
            for ref in attr.find_data("get_attr_expr_term"):
                parts = _address(ref)
                if parts is not None and parts[0] not in ("var", "local", "data", "module"):
                    references.append((".".join(parts), ref.meta.line))
            for part in attr.find_data("string_part"):
                if len(part.children) == 1 and isinstance(part.children[0], Token):
                    references.extend(
                        _template_references(str(part.children[0]), filename, part.meta.line)
                    )
            for template_type in ("heredoc_template", "heredoc_template_trim"):
                for template in attr.find_data(template_type):
                    references.extend(
                        _template_references(
                            str(template.children[0]), filename, template.meta.line
                        )
                    )
            for target, line in references:
                if (
                    target.split(".", 1)[0] in ("var", "local", "data", "module")
                    or target not in seen
                ):
                    continue
                edge_key = (address, target)
                evidence = Evidence(source=f"{filename}:{line}", status="observed")
                if edge_key not in connections or line < int(
                    connections[edge_key].evidence.source.rsplit(":", 1)[1]
                ):
                    connections[edge_key] = Connection(
                        id=f"{address} -> {target}",
                        source=address,
                        target=target,
                        evidence=evidence,
                    )

    graph = Graph(nodes=nodes, connections=[connections[key] for key in sorted(connections)])
    return graph, warnings


def capture_terraform(files: Mapping[str, str]) -> Graph:
    return _capture(files)[0]


@router.post("/api/capture/terraform")
def capture_terraform_endpoint(request: CaptureRequest) -> dict[str, Any]:
    try:
        graph, warnings = _capture(request.files)
    except CaptureError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**graph.model_dump(), "warnings": warnings}
