from dataclasses import dataclass


@dataclass(frozen=True)
class ActionArtifact:
    """In-memory artifact produced by one action and consumed by a later action in the same turn."""

    kind: str
    data: bytes
    mime_type: str = "image/png"
    caption: str = ""
