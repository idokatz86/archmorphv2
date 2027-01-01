"""What an agent on AWS may do, read from the IAM role and policies in its Terraform.

Only code decides. When something cannot be decided, the parts it may touch get a link of
kind ``unknown`` and a warning, never nothing. An explicit ``Deny`` is never used to say that
something holds: the parts it names become unknown too.
"""

import json
from collections.abc import Iterable
from fnmatch import fnmatchcase
from typing import Any

from lark import Tree

from archmorph import capture
from archmorph.graph import MAX_CONNECTIONS, Connection, Evidence, Node, Right, RightName, link_id

AGENTS = {
    "aws_bedrockagentcore_agent_runtime": "role_arn",
    "aws_lambda_function": "role",
}

# What an action means, for the services that the reader knows. The meaning is taken from
# the access level in the AWS Service Authorization Reference, at the address of each service.
# An action that reads and writes, such as rds-data:ExecuteStatement, is ``write``.
SERVICES: dict[str, tuple[str, tuple[str, ...], dict[str, RightName]]] = {
    "s3": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html",
        ("aws_s3_bucket",),
        {
            "getobject": "read",
            "listbucket": "read",
            "putobject": "write",
            "deleteobject": "write",
        },
    ),
    "dynamodb": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazondynamodb.html",
        ("aws_dynamodb_table",),
        {
            "getitem": "read",
            "batchgetitem": "read",
            "query": "read",
            "scan": "read",
            "putitem": "write",
            "updateitem": "write",
            "deleteitem": "write",
            "batchwriteitem": "write",
        },
    ),
    "sqs": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsqs.html",
        ("aws_sqs_queue",),
        {
            "receivemessage": "read",
            "getqueueattributes": "read",
            "sendmessage": "send",
            "deletemessage": "write",
            "purgequeue": "write",
        },
    ),
    "sns": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsns.html",
        ("aws_sns_topic",),
        {"publish": "send", "gettopicattributes": "read"},
    ),
    "ses": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonses.html",
        ("aws_ses_domain_identity", "aws_ses_email_identity", "aws_sesv2_email_identity"),
        {"sendemail": "send", "sendrawemail": "send"},
    ),
    "secretsmanager": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_awssecretsmanager.html",
        ("aws_secretsmanager_secret",),
        {
            "getsecretvalue": "read",
            "describesecret": "read",
            "putsecretvalue": "write",
            "updatesecret": "write",
            "deletesecret": "write",
        },
    ),
    "lambda": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_awslambda.html",
        ("aws_lambda_function",),
        {"invokefunction": "send", "getfunction": "read", "updatefunctioncode": "write"},
    ),
    "rds-data": (
        "https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonrdsdataapi.html",
        ("aws_rds_cluster",),
        {
            "executestatement": "write",
            "batchexecutestatement": "write",
            "begintransaction": "write",
            "committransaction": "write",
            "rollbacktransaction": "write",
        },
    ),
}
_ATTACHERS = ("aws_iam_role_policy", "aws_iam_role_policy_attachment", "aws_iam_policy_attachment")
_SERVICE_OF = {kind: service for service, (_, kinds, _) in SERVICES.items() for kind in kinds}

# A resource in a statement: "*", a part of the design, or None when it is not known.
_Resource = str | None


class _Statement:
    def __init__(self, source: str) -> None:
        self.source = source
        self.effect: str | None = "Allow"
        self.actions: list[str] | None = []
        self.resources: list[_Resource] = []
        self.unclear: list[str] = []  # why the statement cannot be decided


def _children(tree: Tree[Any], kind: str) -> list[Tree[Any]]:
    return [child for child in tree.children if isinstance(child, Tree) and child.data == kind]


class Reader:
    """Reads the rights of each agent with the helpers of the Terraform reader."""

    def __init__(
        self,
        resources: list[tuple[str, Tree[Any], str, str, Tree[Any]]],
        documents: dict[str, tuple[str, Tree[Any]]],
        nodes: list[Node],
        warnings: list[str],
    ) -> None:
        self.resources = {
            f"{kind}.{name}": (filename, body) for filename, _, kind, name, body in resources
        }
        # The parts that give a role a policy, found once for all agents.
        self.attachers = [
            (address, place)
            for address, place in self.resources.items()
            if address.split(".", 1)[0] in _ATTACHERS
        ]
        self.by_role: dict[str, list[_Statement]] = {}
        self.places = {
            f"{kind}.{name}": f"{filename}:{block.meta.line}"
            for filename, block, kind, name, _ in resources
        }
        self.documents = documents
        self.nodes = nodes
        self.warnings = warnings

    # Reading expressions.

    def _single(self, tree: Tree[Any]) -> Tree[Any]:
        return capture._single(tree)

    def _items(self, tree: Tree[Any]) -> list[Tree[Any]]:
        tree = self._single(tree)
        if tree.data == "tuple":
            return [
                self._single(child)
                for child in tree.children
                if isinstance(child, Tree) and child.data != "new_line_or_comment"
            ]
        return [tree]

    def _strings(self, tree: Tree[Any]) -> list[str] | None:
        values = []
        for item in self._items(tree):
            value = capture._literal_string(item)
            if value is None:
                return None
            values.append(value)
        return values

    def _parts(self, tree: Tree[Any], filename: str) -> list[_Resource]:
        """The resources in a list: "*", IDs of parts, or None for one that is not known.

        Only the ARN of a part as it is, or followed by a path such as ``/*``, names the part.
        Anything made from it in another way may name something else, so it is not known."""
        found: list[_Resource] = []
        for item in self._items(tree):
            value = capture._literal_string(item)
            if value is not None:
                found.append("*" if value == "*" else None)
                continue
            address = self._reference(item, ("arn",), path=True)
            found.append(address if address in self.resources else None)
        return found

    def _reference(
        self, tree: Tree[Any], attributes: tuple[str, ...], path: bool = False
    ) -> str | None:
        """The address of a resource that a value names directly, as ``type.name.attribute``,
        or in a template alone, followed by a path when ``path`` is true."""
        tree = self._single(tree)
        if tree.data == "string":
            parts = [child for child in tree.children if isinstance(child, Tree)]
            if len(tree.children) != len(parts) or not parts or len(parts) > 2:
                return None
            first = parts[0].children
            if (
                len(first) != 1
                or not isinstance(first[0], Tree)
                or first[0].data != "interpolation"
            ):
                return None
            if len(parts) == 2:
                rest = parts[1].children
                if not path or len(rest) != 1 or isinstance(rest[0], Tree):
                    return None
                if not str(rest[0]).startswith("/"):
                    return None
            inner = [child for child in first[0].children if isinstance(child, Tree)]
            return self._reference(inner[0], attributes) if len(inner) == 1 else None
        dotted = self._dotted(tree)
        if len(dotted) != 3 or dotted[2] not in attributes:
            return None
        return f"{dotted[0]}.{dotted[1]}"

    def _dotted(self, tree: Tree[Any]) -> list[str]:
        tree = self._single(tree)
        if tree.data == "identifier":
            return [str(tree.children[0])]
        if tree.data != "get_attr_expr_term":
            return []
        base = self._dotted(_children(tree, "expr_term")[0])
        names = [_children(attr, "identifier") for attr in _children(tree, "get_attr")]
        if not base or len(names) != 1 or len(names[0]) != 1:
            return []
        return [*base, str(names[0][0].children[0])]

    def _attributes(self, body: Tree[Any]) -> dict[str, Tree[Any]]:
        return capture._attributes(body)

    def _value(self, attribute: Tree[Any]) -> Tree[Any]:
        return capture._value(attribute)

    def _targets(self, tree: Tree[Any], prefix: str) -> list[str] | None:
        """The parts of a type that a value names directly, or None when it names anything
        else, such as a variable, a literal or a part that is not in the files."""
        attributes = ("arn",) if prefix == "aws_iam_policy." else ("arn", "id", "name")
        found = []
        for item in self._items(tree):
            address = self._reference(item, attributes)
            if address is None or not address.startswith(prefix) or address not in self.resources:
                return None
            found.append(address)
        return found or None

    # Reading policies.

    def _json_statements(self, text: str, source: str) -> list[_Statement]:
        try:
            document = json.loads(text)
        except ValueError, RecursionError:
            return [self._unclear(source, "the policy is not plain JSON")]
        raw = document.get("Statement") if isinstance(document, dict) else None
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            return [self._unclear(source, "the policy has no statements that can be read")]
        statements = []
        for item in raw:
            statement = _Statement(source)
            if not isinstance(item, dict):
                statements.append(self._unclear(source, "a statement cannot be read"))
                continue
            statement.effect = item.get("Effect") if isinstance(item.get("Effect"), str) else None
            statement.actions = _json_list(item.get("Action"))
            written: list[str | None] = list(_json_list(item.get("Resource")) or [])
            written = written or [None]
            statement.resources = ["*" if value == "*" else None for value in written]
            self._check_keys(statement, set(item))
            statements.append(statement)
        return statements

    def _check_keys(self, statement: _Statement, keys: set[str]) -> None:
        if "NotAction" in keys:
            statement.unclear.append("NotAction")
        if "NotResource" in keys:
            statement.unclear.append("NotResource")
        if "Condition" in keys:
            statement.unclear.append("a condition")
        if "Action" not in keys:
            statement.actions = None

    def _object_statements(self, tree: Tree[Any], filename: str) -> list[_Statement]:
        document = capture._plain_map(tree)
        source = f"{filename}:{tree.meta.line}"
        if document is None or "Statement" not in document:
            return [self._unclear(source, "the policy has no statements that can be read")]
        statements = []
        for item in self._items(document["Statement"]):
            source = f"{filename}:{item.meta.line}"
            fields = capture._plain_map(item)
            if fields is None:
                statements.append(self._unclear(source, "a statement cannot be read"))
                continue
            statement = _Statement(source)
            statement.effect = (
                capture._literal_string(self._single(fields["Effect"]))
                if "Effect" in fields
                else None
            )
            statement.actions = self._strings(fields["Action"]) if "Action" in fields else []
            statement.resources = (
                self._parts(fields["Resource"], filename) if "Resource" in fields else [None]
            )
            self._check_keys(statement, set(fields))
            statements.append(statement)
        return statements

    def _document_statements(self, name: str, source: str) -> list[_Statement]:
        if name not in self.documents:
            return [
                self._unclear(source, f"data.aws_iam_policy_document.{name} is not in the files")
            ]
        filename, body = self.documents[name]
        attributes = self._attributes(body)
        statements = []
        for key in (
            "source_policy_documents",
            "override_policy_documents",
            "source_json",
            "override_json",
        ):
            if key in attributes:
                at = f"{filename}:{attributes[key].meta.line}"
                statements.append(self._unclear(at, f"{key} is not read"))
        for block in _children(body, "block"):
            label = str(_children(block, "identifier")[0].children[0])
            line = f"{filename}:{block.meta.line}"
            if label == "dynamic":
                statements.append(self._unclear(line, "a dynamic statement"))
                continue
            if label != "statement":
                continue
            inner = _children(block, "body")[0]
            fields = self._attributes(inner)
            statement = _Statement(line)
            if "effect" in fields:
                statement.effect = capture._literal_string(
                    self._single(self._value(fields["effect"]))
                )
            statement.actions = (
                self._strings(self._value(fields["actions"])) if "actions" in fields else None
            )
            statement.resources = (
                self._parts(self._value(fields["resources"]), filename)
                if "resources" in fields
                else [None]
            )
            for key, words in (("not_actions", "NotAction"), ("not_resources", "NotResource")):
                if key in fields:
                    statement.unclear.append(words)
            if any(
                str(_children(nested, "identifier")[0].children[0]) in ("condition", "dynamic")
                for nested in _children(inner, "block")
            ):
                statement.unclear.append("a condition")
            statements.append(statement)
        return statements

    def _policy(self, attribute: Tree[Any], filename: str) -> list[_Statement]:
        """The statements of a ``policy`` attribute."""
        source = f"{filename}:{attribute.meta.line}"
        tree = self._single(self._value(attribute))
        text = capture._literal_string(tree)
        if text is not None:
            return self._json_statements(text, source)
        if tree.data == "function_call":
            name = str(_children(tree, "identifier")[0].children[0])
            arguments = _children(tree, "arguments")
            items = [
                child
                for child in (arguments[0].children if arguments else [])
                if isinstance(child, Tree) and child.data != "new_line_or_comment"
            ]
            if name == "jsonencode" and len(items) == 1:
                return self._object_statements(self._single(items[0]), filename)
        dotted = self._dotted(tree)
        if (
            len(dotted) == 4
            and dotted[:2] == ["data", "aws_iam_policy_document"]
            and dotted[3]
            in (
                "json",
                "minified_json",
            )
        ):
            return self._document_statements(dotted[2], source)
        return [self._unclear(source, "the policy is not written in the files")]

    def _unclear(self, source: str, reason: str) -> _Statement:
        statement = _Statement(source)
        statement.actions = None
        statement.resources = [None]
        statement.unclear.append(reason)
        return statement

    def _role_statements(self, role: str) -> list[_Statement]:
        filename, body = self.resources[role]
        statements: list[_Statement] = []
        attributes = self._attributes(body)
        for key, reason in (
            ("permissions_boundary", "a permissions boundary"),
            ("managed_policy_arns", "managed_policy_arns"),
            ("inline_policy", "an inline_policy written as an argument"),
        ):
            if key in attributes:
                line = f"{filename}:{attributes[key].meta.line}"
                if key == "managed_policy_arns":
                    value = self._value(attributes[key])
                    policies = self._targets(value, "aws_iam_policy.")
                    if policies is not None and len(policies) == len(self._items(value)):
                        for policy in policies:
                            statements.extend(self._named_policy(policy))
                        continue
                statements.append(self._unclear(line, reason))
        for block in _children(body, "block"):
            label = str(_children(block, "identifier")[0].children[0])
            if label == "dynamic":
                line = f"{filename}:{block.meta.line}"
                statements.append(self._unclear(line, "a dynamic inline_policy"))
            elif label == "inline_policy":
                inner = self._attributes(_children(block, "body")[0])
                if "policy" in inner:
                    statements.extend(self._policy(inner["policy"], filename))
        for address, (other_file, other) in self.attachers:
            kind = address.split(".", 1)[0]
            fields = self._attributes(other)
            key = "roles" if kind == "aws_iam_policy_attachment" else "role"
            if kind == "aws_iam_policy_attachment" and key not in fields:
                continue  # It gives its policy only to users or groups.
            bound = (
                self._targets(self._value(fields[key]), "aws_iam_role.") if key in fields else None
            )
            if bound is None:
                # It may give its policy to this role, so what it gives is not known.
                statements.append(
                    self._unclear(self.places[address], f"the role of {address} is not known")
                )
                continue
            if role not in bound:
                continue
            if kind == "aws_iam_role_policy":
                if "policy" in fields:
                    statements.extend(self._policy(fields["policy"], other_file))
            else:
                line = self.places[address]
                if "policy_arn" not in fields:
                    statements.append(self._unclear(line, "the attached policy is not named"))
                    continue
                value = self._value(fields["policy_arn"])
                arn = capture._literal_string(self._single(value))
                policies = self._targets(value, "aws_iam_policy.")
                if arn is not None and arn.startswith("arn:aws:iam::aws:policy/"):
                    statements.append(self._unclear(line, f"the policy {arn} is managed by AWS"))
                elif policies is None:
                    statements.append(
                        self._unclear(line, "the attached policy is not in the files")
                    )
                else:
                    statements.extend(self._named_policy(policies[0]))
        return statements

    def _named_policy(self, address: str) -> list[_Statement]:
        filename, body = self.resources[address]
        fields = self._attributes(body)
        if "policy" not in fields:
            return [self._unclear(self.places[address], f"{address} has no policy")]
        return self._policy(fields["policy"], filename)

    # Working out the rights.

    def _kinds(self, services: Iterable[str]) -> list[str]:
        return [node.id for node in self.nodes if _SERVICE_OF.get(node.kind) in set(services)]

    def _rights(self, action: str) -> tuple[list[str], dict[str, set[RightName]]]:
        """The services of an action and the rights it gives in each. A service with no
        rights means that the action is not known."""
        lowered = action.lower()
        if lowered == "*":
            every = {service: set(entry[2].values()) for service, entry in SERVICES.items()}
            return list(SERVICES), every
        service, _, name = lowered.partition(":")
        if service not in SERVICES:
            return [], {}
        table = SERVICES[service][2]
        if "*" in name or "?" in name:
            if not any(fnmatchcase(known, name) for known in table):
                return [service], {service: set()}
            return [service], {service: set(table.values())}
        return [service], {service: {table[name]} if name in table else set()}

    def read(self, connections: list[Connection]) -> list[Connection]:
        certain: dict[tuple[str, str], dict[RightName, str]] = {}
        unclear: dict[tuple[str, str], str] = {}
        self.existing = {
            (link.source, link.target) for link in connections if link.kind != "placed_in"
        }
        self.count = len(connections)
        self.added: set[tuple[str, str]] = set()
        for node in self.nodes:
            if node.kind not in AGENTS:
                continue
            filename, body = self.resources[node.id]
            fields = self._attributes(body)
            key = AGENTS[node.kind]
            roles = (
                self._targets(self._value(fields[key]), "aws_iam_role.") if key in fields else None
            )
            if not roles or len(roles) != 1:
                # A role that is named but not in the files may give any right, so the parts
                # that the table knows become unknown. A role given in another way, such as a
                # variable, is not read, as before, so a design without IAM keeps its answers.
                named = (
                    self._reference(self._value(fields[key]), ("arn", "id", "name"))
                    if key in fields
                    else None
                )
                if named is not None and named.startswith("aws_iam_role."):
                    place = f"{filename}:{fields[key].meta.line}"
                    reason = f"its role {named} is not in the files"
                    self._apply(node.id, self._unclear(place, reason), certain, unclear)
                continue
            if roles[0] not in self.by_role:
                self.by_role[roles[0]] = self._role_statements(roles[0])
            for statement in self.by_role[roles[0]]:
                self._apply(node.id, statement, certain, unclear)

        return self._links(connections, certain, unclear)

    def _apply(
        self,
        agent: str,
        statement: _Statement,
        certain: dict[tuple[str, str], dict[RightName, str]],
        unclear: dict[tuple[str, str], str],
    ) -> None:
        reasons = list(statement.unclear)
        if statement.effect is None:
            reasons.append("its effect is not known")
        elif statement.effect == "Deny":
            reasons.append("a Deny is not used to say that something holds")
        elif statement.effect != "Allow":
            reasons.append(f"its effect {statement.effect} is not known")
        rights: dict[str, set[RightName]] = {}
        if statement.actions is None:
            reasons.append("its actions are not known")
            rights = {service: set() for service in SERVICES}
        else:
            for action in statement.actions:
                services, given = self._rights(action)
                for service in services:
                    rights.setdefault(service, set()).update(given[service])
                    if not given[service]:
                        reasons.append(f"the action {action} is not in the table")
                if not services:
                    self.warnings.append(
                        f"{statement.source}: the rights of {action} for {agent} were not read, "
                        "because the table does not know its service"
                    )
        covered = set(rights)
        targets: set[str] = set()
        for resource in statement.resources:
            if resource == "*":
                every = self._kinds(covered)
                if every and not reasons:
                    self.warnings.append(
                        f"{statement.source}: * gives {agent} rights to every part of "
                        f"{', '.join(sorted(covered))} in the design"
                    )
                targets.update(every)
            elif resource is None:
                if covered:
                    reasons.append("a resource is not known")
                targets.update(self._kinds(covered))
            elif _SERVICE_OF.get(self._type(resource) or "") in covered:
                targets.add(resource)
        targets.discard(agent)
        new = {(agent, target) for target in targets} - self.existing - self.added
        if self.count + len(self.added) + len(new) > MAX_CONNECTIONS:
            raise capture.CaptureError(
                f"A design can have at most {MAX_CONNECTIONS:,} links; its rights give more"
            )
        self.added |= new
        if not targets:
            if reasons:
                self.warnings.append(
                    f"{statement.source}: cannot tell what {agent} may do, because "
                    f"{'; '.join(dict.fromkeys(reasons))}; no part of the design that the table "
                    "knows is named"
                )
            return
        if reasons:
            self.warnings.append(
                f"{statement.source}: cannot tell what {agent} may do to "
                f"{', '.join(sorted(targets))}, because {'; '.join(dict.fromkeys(reasons))}"
            )
            for target in targets:
                unclear.setdefault((agent, target), statement.source)
            return
        for target in targets:
            service = _SERVICE_OF[self._type(target) or ""]
            for name in rights.get(service, ()):
                certain.setdefault((agent, target), {}).setdefault(name, statement.source)

    def _type(self, address: str) -> str | None:
        return address.split(".", 1)[0] if address in self.resources else None

    def _links(
        self,
        connections: list[Connection],
        certain: dict[tuple[str, str], dict[RightName, str]],
        unclear: dict[tuple[str, str], str],
    ) -> list[Connection]:
        existing: dict[tuple[str, str], int] = {}
        for index, link in enumerate(connections):
            if link.kind != "placed_in":
                existing.setdefault((link.source, link.target), index)
        result = list(connections)
        ids = {link.id for link in connections}
        for pair in sorted(certain.keys() | unclear.keys()):
            rights = None
            if pair not in unclear:
                rights = [
                    Right(name=name, evidence=Evidence(source=source, status="observed"))
                    for name, source in sorted(certain[pair].items())
                ]
            if pair in existing:
                index = existing[pair]
                result[index] = result[index].model_copy(update={"rights": rights})
                continue
            plain = f"{pair[0]} -> {pair[1]}"
            identifier = link_id(plain if plain not in ids else f"{plain} (rights)")
            ids.add(identifier)
            source = unclear[pair] if rights is None else min(certain[pair].values())
            result.append(
                Connection(
                    id=identifier,
                    source=pair[0],
                    target=pair[1],
                    evidence=Evidence(source=source, status="observed"),
                    kind="unknown" if rights is None else "needs",
                    kind_status="observed" if rights is None else "inferred",
                    rights=rights,
                )
            )
        return result


def _json_list(value: Any) -> list[str] | None:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return None
