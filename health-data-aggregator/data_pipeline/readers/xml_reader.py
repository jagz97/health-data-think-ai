"""
XML Reader - Handles XML files with XPath-based record extraction.

Supports:
- XPath expressions for record selection
- Attribute and text content extraction
- Nested element flattening
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generator, Dict, List, Optional
import xml.etree.ElementTree as ET

from .base import FormatReader, ReaderConfig


@dataclass
class XMLReaderConfig(ReaderConfig):
    """XML-specific configuration."""

    # XPath to select record elements
    # Examples: ".//Record", "./data/item", ".//meal/dish"
    records_xpath: str = ".//*"

    # How to handle attributes vs child elements
    include_attributes: bool = True
    include_text: bool = True
    text_key: str = "_text"  # Key for element text content

    # Flatten child elements into record dict
    flatten_children: bool = True
    max_depth: int = 2  # Max depth for flattening

    # Namespace handling
    namespaces: Dict[str, str] = field(default_factory=dict)


class XMLReader(FormatReader):
    """
    Reader for XML files.

    Uses XPath to select records and flattens them to dictionaries.

    Examples:
        # Simple XML
        # <data><item name="a" value="1"/><item name="b" value="2"/></data>
        config = XMLReaderConfig(records_xpath=".//item")
        reader = XMLReader("data.xml", config)

        # Nested XML
        # <export><Record type="steps" value="1000" startDate="2024-01-01"/></export>
        config = XMLReaderConfig(records_xpath=".//Record")
        reader = XMLReader("apple_health.xml", config)
    """

    def __init__(
        self,
        file_path: str | Path,
        config: XMLReaderConfig | None = None,
    ):
        super().__init__(file_path, config or XMLReaderConfig())
        self.xml_config: XMLReaderConfig = self.config  # type: ignore

    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read XML file and yield dictionaries.

        Yields:
            Dict for each matched element
        """
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        try:
            tree = ET.parse(self.file_path)
            root = tree.getroot()
        except ET.ParseError as e:
            self._log_error(f"Invalid XML: {e}")
            if not self.config.skip_errors:
                raise
            return

        # Find all matching elements
        try:
            if self.xml_config.namespaces:
                elements = root.findall(
                    self.xml_config.records_xpath,
                    self.xml_config.namespaces,
                )
            else:
                elements = root.findall(self.xml_config.records_xpath)
        except Exception as e:
            self._log_error(f"XPath error: {e}")
            if not self.config.skip_errors:
                raise
            return

        # Convert each element to dict
        for elem in elements:
            if self.config.max_rows and self._row_count >= self.config.max_rows:
                break

            try:
                record = self._element_to_dict(elem)
                if record:
                    yield record
                    self._row_count += 1
            except Exception as e:
                self._log_error(f"Element conversion error: {e}")
                if not self.config.skip_errors:
                    raise

    def _element_to_dict(
        self,
        elem: ET.Element,
        depth: int = 0,
    ) -> Dict[str, Any]:
        """
        Convert an XML element to a dictionary.

        Args:
            elem: XML element
            depth: Current recursion depth

        Returns:
            Dictionary representation
        """
        result: Dict[str, Any] = {}

        # Add tag name
        result["_tag"] = self._strip_namespace(elem.tag)

        # Add attributes
        if self.xml_config.include_attributes:
            for key, value in elem.attrib.items():
                result[self._strip_namespace(key)] = value

        # Add text content
        if self.xml_config.include_text and elem.text:
            text = elem.text.strip()
            if text:
                result[self.xml_config.text_key] = text

        # Add child elements
        if self.xml_config.flatten_children and depth < self.xml_config.max_depth:
            for child in elem:
                child_tag = self._strip_namespace(child.tag)

                # If child has no children, just get text/attributes
                if len(child) == 0:
                    if child.text and child.text.strip():
                        result[child_tag] = child.text.strip()
                    elif child.attrib:
                        # If only attributes, flatten them with prefix
                        for key, value in child.attrib.items():
                            result[f"{child_tag}_{self._strip_namespace(key)}"] = value
                else:
                    # Recurse for nested children
                    child_dict = self._element_to_dict(child, depth + 1)
                    if child_tag in result:
                        # Multiple children with same tag - make list
                        if not isinstance(result[child_tag], list):
                            result[child_tag] = [result[child_tag]]
                        result[child_tag].append(child_dict)
                    else:
                        result[child_tag] = child_dict

        return result

    def _strip_namespace(self, tag: str) -> str:
        """Remove namespace prefix from tag."""
        if "}" in tag:
            return tag.split("}", 1)[1]
        return tag


class XMLStreamReader(FormatReader):
    """
    Streaming XML reader for large files.

    Uses iterparse to avoid loading entire file into memory.
    """

    def __init__(
        self,
        file_path: str | Path,
        config: XMLReaderConfig | None = None,
    ):
        super().__init__(file_path, config or XMLReaderConfig())
        self.xml_config: XMLReaderConfig = self.config  # type: ignore

    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Stream XML file and yield dictionaries.

        Uses iterparse for memory efficiency with large files.
        """
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        # Extract the target tag from XPath (simplified)
        target_tag = self._extract_target_tag()

        try:
            context = ET.iterparse(
                self.file_path,
                events=("end",),
            )

            for event, elem in context:
                tag = self._strip_namespace(elem.tag)

                if tag == target_tag:
                    if self.config.max_rows and self._row_count >= self.config.max_rows:
                        break

                    record = self._element_to_dict_simple(elem)
                    if record:
                        yield record
                        self._row_count += 1

                    # Clear element to free memory
                    elem.clear()

        except ET.ParseError as e:
            self._log_error(f"XML parse error: {e}")
            if not self.config.skip_errors:
                raise

    def _extract_target_tag(self) -> str:
        """Extract target tag name from XPath."""
        xpath = self.xml_config.records_xpath

        # Simple extraction - just get the last part
        # ".//Record" -> "Record"
        # "./data/item" -> "item"
        if "/" in xpath:
            return xpath.split("/")[-1]
        return xpath.replace(".", "").replace("*", "")

    def _element_to_dict_simple(self, elem: ET.Element) -> Dict[str, Any]:
        """Simple element to dict conversion for streaming."""
        result: Dict[str, Any] = {}

        # Add attributes
        for key, value in elem.attrib.items():
            result[self._strip_namespace(key)] = value

        # Add text
        if elem.text and elem.text.strip():
            result["_text"] = elem.text.strip()

        # Add immediate children's text
        for child in elem:
            child_tag = self._strip_namespace(child.tag)
            if child.text and child.text.strip():
                result[child_tag] = child.text.strip()

        return result

    def _strip_namespace(self, tag: str) -> str:
        """Remove namespace prefix from tag."""
        if "}" in tag:
            return tag.split("}", 1)[1]
        return tag
