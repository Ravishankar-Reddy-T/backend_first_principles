from urllib.parse import urlsplit, parse_qs
from models import Request

class Router:

    def __init__(self):
        self.routes = {}

    def register(self, method, path, handler):
        key = (method, path)
        self.routes[key] = handler

    def match(self, pattern, path):
        pattern_parts = pattern.strip("/").split("/")
        path_parts = path.strip("/").split("/")

        if len(pattern_parts) != len(path_parts):
            return

        params = {}

        for pattern, path in zip(pattern_parts, path_parts):
            if ":" in pattern:
                params[pattern[1:]] = path
            elif pattern != path:
                return None

        return params

    def dispatch(self, method, url):
        parts = urlsplit(url)

        path = parts.path
        query = parse_qs(parts.query)

        for (registered_method, pattern), handler in self.routes.items():
            
            if registered_method != method:
                continue
            
            extracted_params = self.match(pattern, path)

            if extracted_params is not None:
                request = Request(method=method, path=path, params=extracted_params, query=query)
                return handler(request)

        return None
