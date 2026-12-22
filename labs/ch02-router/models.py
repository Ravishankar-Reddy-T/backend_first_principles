from dataclasses import dataclass, field


@dataclass
class Request:
    method: str
    path: str
    params: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)


@dataclass
class Response:
    status: int
    body: str