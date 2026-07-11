#!/usr/bin/env python3
"""Generate ROS 2 IDL interfaces from Synapse FlatBuffers schemas.

The generator intentionally targets the FlatBuffers subset used by
synapse_fbs. It does not serialize anything: generated ROS objects are local
clones and the bridge performs explicit CDR <-> FlatBuffers conversion.
"""

from __future__ import annotations

import argparse
import dataclasses
import pathlib
import re
import sys
from collections import defaultdict


SCALARS = {
    "bool": "boolean",
    "byte": "int8",
    "ubyte": "uint8",
    "short": "int16",
    "ushort": "uint16",
    "int": "int32",
    "uint": "uint32",
    "long": "int64",
    "ulong": "uint64",
    "float": "float",
    "double": "double",
    "string": "string",
}

TOKEN_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|'
    r"-?0[xX][0-9a-fA-F]+|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|"
    r"[A-Za-z_][A-Za-z0-9_]*|[{}\[\]():;,.=]"
)


@dataclasses.dataclass(frozen=True)
class TypeRef:
    name: str
    vector: bool = False
    array_size: int | None = None


@dataclasses.dataclass(frozen=True)
class Field:
    name: str
    type_ref: TypeRef


@dataclasses.dataclass(frozen=True)
class EnumValue:
    name: str
    value: int


@dataclasses.dataclass(frozen=True)
class Definition:
    kind: str
    namespace: str
    name: str
    fields: tuple[Field, ...] = ()
    underlying: str = "ubyte"
    values: tuple[EnumValue, ...] = ()
    bit_flags: bool = False
    variants: tuple[str, ...] = ()

    @property
    def fq_name(self) -> str:
        return f"{self.namespace}.{self.name}" if self.namespace else self.name


class ParseError(RuntimeError):
    pass


class Parser:
    def __init__(self, path: pathlib.Path, text: str):
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        text = re.sub(r"//[^\n]*", "", text)
        self.path = path
        self.tokens = TOKEN_RE.findall(text)
        self.index = 0
        self.namespace = ""
        self.definitions: list[Definition] = []

    def peek(self, offset: int = 0) -> str | None:
        index = self.index + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def take(self, expected: str | None = None) -> str:
        token = self.peek()
        if token is None:
            raise ParseError(f"{self.path}: unexpected end of file")
        if expected is not None and token != expected:
            raise ParseError(
                f"{self.path}: expected {expected!r}, got {token!r} at token {self.index}"
            )
        self.index += 1
        return token

    def qualified_name(self) -> str:
        parts = [self.take()]
        while self.peek() == ".":
            self.take(".")
            parts.append(self.take())
        return ".".join(parts)

    def skip_to_semicolon(self) -> None:
        depth = 0
        while self.peek() is not None:
            token = self.take()
            if token in ("(", "[", "{"):
                depth += 1
            elif token in (")", "]", "}"):
                depth -= 1
            elif token == ";" and depth == 0:
                return
        raise ParseError(f"{self.path}: missing semicolon")

    def parse(self) -> list[Definition]:
        while self.peek() is not None:
            keyword = self.take()
            if keyword == "namespace":
                self.namespace = self.qualified_name()
                self.take(";")
            elif keyword in ("include", "root_type", "file_identifier", "attribute"):
                self.skip_to_semicolon()
            elif keyword in ("struct", "table"):
                self.parse_object(keyword)
            elif keyword == "enum":
                self.parse_enum()
            elif keyword == "union":
                self.parse_union()
            else:
                raise ParseError(f"{self.path}: unsupported top-level token {keyword!r}")
        return self.definitions

    def parse_type(self) -> TypeRef:
        if self.peek() == "[":
            self.take("[")
            name = self.qualified_name()
            array_size = None
            if self.peek() == ":":
                self.take(":")
                array_size = int(self.take(), 0)
            self.take("]")
            return TypeRef(name, vector=array_size is None, array_size=array_size)
        return TypeRef(self.qualified_name())

    def parse_object(self, kind: str) -> None:
        name = self.take()
        if self.peek() == "(":
            self.skip_group("(", ")")
        self.take("{")
        fields: list[Field] = []
        while self.peek() != "}":
            field_name = self.take()
            self.take(":")
            type_ref = self.parse_type()
            self.skip_to_semicolon()
            fields.append(Field(field_name, type_ref))
        self.take("}")
        self.definitions.append(
            Definition(kind, self.namespace, name, fields=tuple(fields))
        )

    def skip_group(self, opening: str, closing: str) -> None:
        self.take(opening)
        depth = 1
        while depth:
            token = self.take()
            if token == opening:
                depth += 1
            elif token == closing:
                depth -= 1

    def parse_enum(self) -> None:
        name = self.take()
        self.take(":")
        underlying = self.take()
        bit_flags = False
        if self.peek() == "(":
            self.take("(")
            attributes = []
            while self.peek() != ")":
                token = self.take()
                if token != ",":
                    attributes.append(token)
            self.take(")")
            bit_flags = "bit_flags" in attributes
        self.take("{")
        values: list[EnumValue] = []
        next_value = 0
        while self.peek() != "}":
            value_name = self.take()
            value = next_value
            if self.peek() == "=":
                self.take("=")
                value = int(self.take(), 0)
            wire_value = 1 << value if bit_flags else value
            values.append(EnumValue(value_name, wire_value))
            next_value = value + 1
            if self.peek() == ",":
                self.take(",")
        self.take("}")
        self.definitions.append(
            Definition(
                "enum",
                self.namespace,
                name,
                underlying=underlying,
                values=tuple(values),
                bit_flags=bit_flags,
            )
        )

    def parse_union(self) -> None:
        name = self.take()
        self.take("{")
        variants: list[str] = []
        while self.peek() != "}":
            variants.append(self.qualified_name())
            if self.peek() == ",":
                self.take(",")
        self.take("}")
        self.definitions.append(
            Definition("union", self.namespace, name, variants=tuple(variants))
        )


class Generator:
    def __init__(self, package: str, definitions: list[Definition]):
        self.package = package
        self.definitions = definitions
        self.by_fq_name = {definition.fq_name: definition for definition in definitions}
        self.by_short_name: dict[str, list[Definition]] = defaultdict(list)
        for definition in definitions:
            self.by_short_name[definition.name].append(definition)
        if len(self.by_fq_name) != len(definitions):
            raise ParseError("duplicate fully qualified FlatBuffers definition")
        collisions = [name for name, items in self.by_short_name.items() if len(items) > 1]
        if collisions:
            raise ParseError(
                "ROS interface name collisions across FlatBuffers namespaces: "
                + ", ".join(sorted(collisions))
            )

    def resolve(self, name: str, context: Definition) -> Definition:
        if name in self.by_fq_name:
            return self.by_fq_name[name]
        local = f"{context.namespace}.{name}" if context.namespace else name
        if local in self.by_fq_name:
            return self.by_fq_name[local]
        matches = self.by_short_name.get(name, [])
        if len(matches) == 1:
            return matches[0]
        raise ParseError(f"{context.fq_name}: cannot resolve type {name!r}")

    def idl_type(self, type_ref: TypeRef, context: Definition) -> tuple[str, Definition | None]:
        scalar = SCALARS.get(type_ref.name)
        dependency = None
        if scalar is None:
            dependency = self.resolve(type_ref.name, context)
            if dependency.kind == "enum":
                scalar = SCALARS[dependency.underlying]
                dependency = None
            else:
                scalar = f"{self.package}::msg::{dependency.name}"
        if type_ref.vector:
            scalar = f"sequence<{scalar}>"
        return scalar, dependency

    @staticmethod
    def constant_name(name: str) -> str:
        value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
        return re.sub(r"[^A-Za-z0-9]+", "_", value).upper()

    @staticmethod
    def snake_case(name: str) -> str:
        value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
        return value.lower()

    @staticmethod
    def rust_synapse_type(definition: Definition) -> str:
        module = definition.namespace.rsplit(".", 1)[-1]
        return f"synapse_fbs::{module}::{definition.name}"

    def render_rust_conversions(self) -> str:
        lines = [
            "// Generated from synapse_fbs at Cargo build time. Do not edit.",
            "",
        ]
        for definition in sorted(self.definitions, key=lambda item: item.name):
            if definition.kind != "struct":
                continue
            function = self.snake_case(definition.name)
            synapse_type = self.rust_synapse_type(definition)
            ros_type = f"csyn_msgs::msg::{definition.name}"
            lines.extend(
                [
                    f"pub fn {function}_from_synapse(value: &{synapse_type}) -> {ros_type} {{",
                    f"    {ros_type} {{",
                ]
            )
            for field in definition.fields:
                resolved = None
                if field.type_ref.name not in SCALARS:
                    resolved = self.resolve(field.type_ref.name, definition)
                if resolved is None:
                    expression = f"value.{field.name}()"
                elif resolved.kind == "enum":
                    if resolved.bit_flags:
                        expression = f"value.{field.name}().bits()"
                    else:
                        expression = f"value.{field.name}().0"
                elif resolved.kind == "struct":
                    nested = self.snake_case(resolved.name)
                    expression = f"{nested}_from_synapse(value.{field.name}())"
                else:
                    raise ParseError(
                        f"{definition.fq_name}: unsupported struct field {field.name}"
                    )
                lines.append(f"        {field.name}: {expression},")
            lines.extend(["    }", "}", ""])

            lines.append(
                f"pub fn {function}_to_synapse(value: &{ros_type}) -> {synapse_type} {{"
            )
            nested_fields = []
            for field in definition.fields:
                if field.type_ref.name in SCALARS:
                    continue
                resolved = self.resolve(field.type_ref.name, definition)
                if resolved.kind == "struct":
                    nested_fields.append((field, resolved))
                    nested = self.snake_case(resolved.name)
                    lines.append(
                        f"    let {field.name} = {nested}_to_synapse(&value.{field.name});"
                    )
            lines.append(f"    {synapse_type}::new(")
            for field in definition.fields:
                if field.type_ref.name in SCALARS:
                    expression = f"value.{field.name}"
                else:
                    resolved = self.resolve(field.type_ref.name, definition)
                    if resolved.kind == "enum":
                        enum_type = self.rust_synapse_type(resolved)
                        if resolved.bit_flags:
                            expression = (
                                f"{enum_type}::from_bits_retain(value.{field.name})"
                            )
                        else:
                            expression = f"{enum_type}(value.{field.name})"
                    else:
                        expression = f"&{field.name}"
                lines.append(f"        {expression},")
            lines.extend(["    )", "}", ""])
        return "\n".join(lines)

    def render_enum(self, definition: Definition) -> str:
        underlying = SCALARS[definition.underlying]
        lines = [self.header(definition)]
        lines.append(f"    module {definition.name}_Constants {{")
        if definition.bit_flags:
            lines.append(f"      const {underlying} NONE = 0;")
        for value in definition.values:
            lines.append(
                f"      const {underlying} {self.constant_name(value.name)} = {value.value};"
            )
        if definition.bit_flags:
            any_value = 0
            for value in definition.values:
                any_value |= value.value
            lines.append(f"      const {underlying} ANY = {any_value};")
        lines.extend(
            [
                "    };",
                f"    struct {definition.name} {{",
                f"      {underlying} value;",
                "    };",
                "  };",
                "};",
                "",
            ]
        )
        return "\n".join(lines)

    def render_union(self, definition: Definition) -> str:
        lines = [self.header(definition)]
        lines.append(f"    module {definition.name}_Constants {{")
        lines.append("      const uint8 NONE = 0;")
        for index, variant in enumerate(definition.variants, start=1):
            lines.append(
                f"      const uint8 {self.constant_name(variant.rsplit('.', 1)[-1])} = {index};"
            )
        lines.extend(
            [
                "    };",
                f"    struct {definition.name} {{",
                "      uint8 type;",
                "      sequence<uint8> data;",
                "    };",
                "  };",
                "};",
                "",
            ]
        )
        return "\n".join(lines)

    def header(self, definition: Definition) -> str:
        return "\n".join(
            [
                "// Generated at configure time from synapse_fbs. Do not edit.",
                f"// Source type: {definition.fq_name} ({definition.kind})",
                "",
                f"module {self.package} {{",
                "  module msg {",
            ]
        )

    def render_object(self, definition: Definition) -> str:
        dependencies: dict[str, Definition] = {}
        declarations: list[str] = []
        for field in definition.fields:
            idl_type, dependency = self.idl_type(field.type_ref, definition)
            if dependency is not None and dependency.name != definition.name:
                dependencies[dependency.name] = dependency
            if field.type_ref.array_size is not None:
                declarations.append(
                    f"      {idl_type} {field.name}[{field.type_ref.array_size}];"
                )
            else:
                declarations.append(f"      {idl_type} {field.name};")

        includes = [
            f'#include "{self.package}/msg/{name}.idl"'
            for name in sorted(dependencies)
        ]
        parts = ["// Generated at configure time from synapse_fbs. Do not edit."]
        parts.append(f"// Source type: {definition.fq_name} ({definition.kind})")
        if includes:
            parts.extend(["", *includes])
        parts.extend(
            [
                "",
                f"module {self.package} {{",
                "  module msg {",
                f"    struct {definition.name} {{",
                *declarations,
                "    };",
                "  };",
                "};",
                "",
            ]
        )
        return "\n".join(parts)

    def write(self, output_dir: pathlib.Path) -> list[pathlib.Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        expected_names = {f"{definition.name}.idl" for definition in self.definitions}
        for stale_path in output_dir.glob("*.idl"):
            if stale_path.name not in expected_names:
                stale_path.unlink()
        for definition in sorted(self.definitions, key=lambda item: item.name):
            if definition.kind == "enum":
                contents = self.render_enum(definition)
            elif definition.kind == "union":
                contents = self.render_union(definition)
            else:
                contents = self.render_object(definition)
            path = output_dir / f"{definition.name}.idl"
            if not path.exists() or path.read_text(encoding="utf-8") != contents:
                path.write_text(contents, encoding="utf-8")
            paths.append(path)
        return paths


def load_definitions(schema_dir: pathlib.Path) -> list[Definition]:
    schemas = sorted(schema_dir.glob("*.fbs"))
    if not schemas:
        raise ParseError(f"no .fbs files found in {schema_dir}")
    definitions: list[Definition] = []
    for schema in schemas:
        definitions.extend(Parser(schema, schema.read_text(encoding="utf-8")).parse())
    return definitions


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema-dir", type=pathlib.Path, required=True)
    parser.add_argument("--output-dir", type=pathlib.Path, required=True)
    parser.add_argument("--package", default="csyn_msgs")
    parser.add_argument("--rust-conversions-out", type=pathlib.Path)
    parser.add_argument("--print-files", action="store_true")
    args = parser.parse_args()

    try:
        definitions = load_definitions(args.schema_dir)
        generator = Generator(args.package, definitions)
        paths = generator.write(args.output_dir)
        if args.rust_conversions_out:
            args.rust_conversions_out.parent.mkdir(parents=True, exist_ok=True)
            contents = generator.render_rust_conversions()
            if (
                not args.rust_conversions_out.exists()
                or args.rust_conversions_out.read_text(encoding="utf-8") != contents
            ):
                args.rust_conversions_out.write_text(contents, encoding="utf-8")
    except (OSError, ParseError, ValueError) as error:
        print(f"generate_idl.py: error: {error}", file=sys.stderr)
        return 1

    if args.print_files:
        for path in paths:
            print(path)
    else:
        print(f"generated {len(paths)} ROS 2 IDL interfaces in {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
