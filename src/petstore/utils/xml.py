"""XML bodies that follow the spec's ``xml`` names (F1, DEV-10).

The Petstore consumes XML on ``POST /pet`` and ``PUT /pet`` and produces it on every operation except
``getInventory`` and ``uploadFile``. Element names come from the spec:

- a definition's root element is its ``xml.name`` (``<Pet>``, ``<Order>``, ``<User>``, ``<Category>``);
- a property is an element named after the property (``<photoUrls>``, ``<category>``, ``<userStatus>``) unless
  the property schema has its own ``xml.name``;
- an array with ``xml.wrapped`` is a wrapper element holding one element per item, named by the item's
  ``xml.name`` (``<photoUrls><photoUrl>``, ``<tags><tag>``). The ``tag`` name sits next to a ``$ref``
  (DEV-10), so it is read from the raw item schema before the reference is resolved;
- a top-level array (``findByStatus``) is any root (the server sends ``<pets>``) holding one element per item.

Usage::

    body = pet_to_xml(pet)                                   # '<Pet><id>1</id>...</Pet>'
    data = xml_to_dict(text, {"$ref": "#/definitions/Pet"})  # {'id': 1, 'photoUrls': ['u1'], ...}

``xml_to_dict`` with a schema converts leaf text to the schema's JSON type (``"1"`` → ``1``, ``"false"`` →
``False``), so the result can be checked with the same JSON Schema as a JSON body. Text that does not convert
is kept as a string, and elements the schema does not describe are kept too, so schema validation still
reports them. Without a schema every leaf is a string.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from typing import Any, Final

from petstore.models import Pet
from petstore.utils.spec import resolve_pointer

XML_MEDIA_TYPES: Final = frozenset({"application/xml", "text/xml"})
PET_SCHEMA: Final[Mapping[str, Any]] = {"$ref": "#/definitions/Pet"}

Schema = Mapping[str, Any]


class XmlFormatError(ValueError):
    """The text is not well-formed XML."""


def is_xml(content_type: str | None) -> bool:
    """Whether a Content-Type header names XML (``application/xml``, ``text/xml``, ``...+xml``)."""
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    return media_type in XML_MEDIA_TYPES or media_type.endswith("+xml")


def pet_to_xml(pet: Pet) -> str:
    """Serialise a Pet as the spec's XML (``<Pet>`` root, wrapped ``photoUrls`` and ``tags``), without an XML
    declaration. ``None`` fields are left out, as in the JSON body."""
    return to_xml(pet.model_dump(mode="json", by_alias=True, exclude_none=True), PET_SCHEMA)


def to_xml(data: Mapping[str, Any], schema: Schema, *, document: Any = None) -> str:
    """Serialise JSON-shaped ``data`` (spec names) as XML following ``schema``'s ``xml`` names.

    Properties are written in the schema's order; keys the schema does not describe are written last, as
    elements named after the key. ``document`` (for ``$ref``) defaults to the pinned spec.
    """
    resolved = _resolve(schema, document)
    root = ET.Element(_root_name(schema, resolved, default="root"))
    _encode_object(root, data, resolved, document)
    return ET.tostring(root, encoding="unicode")


def xml_to_dict(text: str | bytes, schema: Schema | None = None, *, document: Any = None) -> Any:
    """Parse an XML body into JSON-shaped data (spec names), dropping the root element's name.

    With ``schema`` (e.g. ``{"$ref": "#/definitions/Pet"}``) leaves get the schema's types and wrapped arrays
    become lists; without it, leaves are strings and repeated elements become lists. ``document`` (for
    ``$ref``) defaults to the pinned spec. Raises :class:`XmlFormatError` on malformed XML.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise XmlFormatError(f"the body is not well-formed XML: {error}") from error
    if schema is None:
        return _generic(root)
    return _decode(root, schema, document)


# Encoding


def _encode_object(parent: ET.Element, data: Mapping[str, Any], schema: Schema, document: Any) -> None:
    properties: Mapping[str, Schema] = schema.get("properties", {})
    ordered = [key for key in properties if key in data] + [key for key in data if key not in properties]
    for key in ordered:
        value = data[key]
        if value is None:
            continue
        raw = properties.get(key, {})
        resolved = _resolve(raw, document)
        if isinstance(value, list):
            _encode_array(parent, key, value, raw, resolved, document)
        else:
            _encode_value(ET.SubElement(parent, _xml_name(raw, default=key)), value, resolved, document)


def _encode_array(
    parent: ET.Element, key: str, values: list[Any], raw: Schema, resolved: Schema, document: Any
) -> None:
    items_raw: Schema = resolved.get("items", {})
    items = _resolve(items_raw, document)
    if resolved.get("xml", {}).get("wrapped"):
        holder = ET.SubElement(parent, _xml_name(raw, default=key))
        item_name = _root_name(items_raw, items, default=key)
    else:
        holder, item_name = parent, _xml_name(raw, default=key)
    for value in values:
        _encode_value(ET.SubElement(holder, item_name), value, items, document)


def _encode_value(element: ET.Element, value: Any, schema: Schema, document: Any) -> None:
    if isinstance(value, Mapping):
        _encode_object(element, value, schema, document)
    elif isinstance(value, bool):
        element.text = "true" if value else "false"
    else:
        element.text = str(value)


# Decoding


def _decode(element: ET.Element, schema: Schema, document: Any) -> Any:
    resolved = _resolve(schema, document)
    kind = _type_of(resolved)
    if kind == "array":
        items_raw: Schema = resolved.get("items", {})
        return [_decode(child, items_raw, document) for child in element]
    if kind == "object":
        return _decode_object(element, resolved, document)
    if len(element):  # a structure where the schema expects a scalar (e.g. DEV-23 login): keep it
        return _generic(element)
    return _scalar(element.text or "", kind)


def _decode_object(element: ET.Element, schema: Schema, document: Any) -> dict[str, Any]:
    properties: Mapping[str, Schema] = schema.get("properties", {})
    by_tag: dict[str, tuple[str, Schema]] = {}
    unwrapped: dict[str, tuple[str, Schema]] = {}
    for key, raw in properties.items():
        resolved = _resolve(raw, document)
        by_tag[_xml_name(raw, default=key)] = (key, raw)
        if _type_of(resolved) == "array" and not resolved.get("xml", {}).get("wrapped"):
            unwrapped[_xml_name(raw, default=key)] = (key, raw)
    extra = schema.get("additionalProperties")
    result: dict[str, Any] = {}
    for child in element:
        if child.tag in unwrapped:  # an unwrapped array: one element per item, under the parent
            key, raw = unwrapped[child.tag]
            items: Schema = _resolve(raw, document).get("items", {})
            result.setdefault(key, []).append(_decode(child, items, document))
        elif child.tag in by_tag:
            key, raw = by_tag[child.tag]
            result[key] = _decode(child, raw, document)
        elif isinstance(extra, Mapping):
            result[child.tag] = _decode(child, extra, document)
        else:  # not in the schema: kept, so the schema check still sees it
            _add_repeated(result, child.tag, _generic(child))
    return result


def _generic(element: ET.Element) -> Any:
    if not len(element):
        return element.text or ""
    result: dict[str, Any] = {}
    for child in element:
        _add_repeated(result, child.tag, _generic(child))
    return result


def _add_repeated(result: dict[str, Any], key: str, value: Any) -> None:
    if key not in result:
        result[key] = value
    elif isinstance(result[key], list):
        result[key].append(value)
    else:
        result[key] = [result[key], value]


def _scalar(text: str, kind: str | None) -> Any:
    try:
        if kind == "integer":
            return int(text)
        if kind == "number":
            return float(text)
    except ValueError:
        return text
    if kind == "boolean" and text in {"true", "false"}:
        return text == "true"
    return text


# Schema helpers


def _resolve(schema: Schema, document: Any) -> Schema:
    seen = 0
    while "$ref" in schema:
        target: Schema = resolve_pointer(schema["$ref"], document)
        schema, seen = target, seen + 1
        if seen > 20:
            raise ValueError("$ref chain too deep")
    return schema


def _type_of(schema: Schema) -> str | None:
    kind = schema.get("type")
    if kind is None and ("properties" in schema or "additionalProperties" in schema):
        return "object"
    return kind if isinstance(kind, str) else None


def _xml_name(schema: Schema, *, default: str) -> str:
    """A property's element name: its own ``xml.name`` (next to a ``$ref`` too), else the property name."""
    name = schema.get("xml", {}).get("name")
    return name if isinstance(name, str) else default


def _root_name(raw: Schema, resolved: Schema, *, default: str) -> str:
    """A root or array-item element name: the raw schema's ``xml.name`` (DEV-10), else the definition's."""
    for candidate in (raw, resolved):
        name = candidate.get("xml", {}).get("name")
        if isinstance(name, str):
            return name
    return default
