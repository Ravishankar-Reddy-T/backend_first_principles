from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import hashlib
import secrets
from http.cookies import SimpleCookie
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime

products = [
    {"id": 1, "name": "Laptop", "price": 65000},
    {"id": 2, "name": "Mouse", "price": 1200},
    {"id": 3, "name": "Keyboard", "price": 2500}
]
products_last_modified = datetime.now(timezone.utc)

idempotency_store = {}
orders = {}

users = {"ravi": {"password": "shop123", "username": "ravi"}}
sessions = {}


class ShopSphereHandler(BaseHTTPRequestHandler):

    def generate_etag(self, body):

        if isinstance(body, str):
            body = body.encode('utf-8')

        digest = hashlib.sha256(body).hexdigest

        return f'"{digest}"'

    def get_last_modified(self):
        dt = products_last_modified

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return format_datetime(dt, usegmt=True)

    def send_redirect(self, status_code, location):
        self.send_response(status_code)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_cors_headers()
        self.end_headers()

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "http://localhost:3000")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers", "Content-Type, Idempotency-Key"
        )

    def send_json_response(self, status_code, data, custom_headers=None):
        body = json.dumps(data).encode("utf-8")

        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_cors_headers()

        # Add optional custom headers
        if custom_headers:
            for name, value in custom_headers.items():
                self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)

    def send_error_response(self, status_code, message):
        self.send_json_response(status_code, {"error": message})

    def extract_data(self):
        # 2. Validate Content-Length
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.send_error_response(400, "Invalid Content-Length")
            return

        if content_length <= 0:
            self.send_error_response(400, "Request body cannot be empty")
            return

        if content_length > 1_000_000:
            self.send_error_response(413, "Request body too large")
            return

        # 3. Read and decode request body
        body = self.rfile.read(content_length)

        if len(body) != content_length:
            self.send_error_response(400, "Incomplete request body")
            return

        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_error_response(400, "Invalid JSON or UTF-8 encoding")
            return

        # 4. Validate JSON structure
        if not isinstance(data, dict):
            self.send_error_response(422, "Request body must be a JSON object")
            return

        return data

    def get_session_cookie(self):
        cookie_header = self.headers.get("Cookie", "")

        cookie = SimpleCookie()
        cookie.load(cookie_header)

        return cookie.get("session_id")

    def get_session(self):
        session_cookie = self.get_session_cookie()

        if not session_cookie:
            return None

        session_id = session_cookie.value

        return sessions.get(session_id)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        if self.path == "/health":
            self.send_json_response(200, {"status": "ok", "service": "ShopSphere"})
            return

        elif self.path == "/profile":
            session = self.get_session()

            if not session:
                self.send_error_response(401, "Authentication required")
                return

            self.send_json_response(200, {"username": session["username"]})
            return

        elif self.path == "/old-products":
            self.send_redirect(302, "/products")
            return

        self.send_error_response(404, "Route not found")

    def do_POST(self):
        if self.path == "/orders":
            # 1. Validate idempotency key
            idempotency_key = self.headers.get("Idempotency-Key", "").strip()

            if not idempotency_key:
                self.send_error_response(400, "Idempotency-Key required")
                return
            data = self.extract_data()
            if data is None:
                return

            # 5. Validate product
            product = data.get("product")

            if not isinstance(product, str) or not product.strip():
                self.send_error_response(422, "Product must be a non-empty string")
                return

            # 6. Validate quantity
            quantity = data.get("quantity")

            if (
                not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                self.send_error_response(422, "Quantity must be a positive integer")
                return

            # 7. Generate normalized payload fingerprint
            normalized_data = {"product": product.strip(), "quantity": quantity}

            payload_hash = hashlib.sha256(
                json.dumps(normalized_data, sort_keys=True).encode("utf-8")
            ).hexdigest()

            # 8. Check existing idempotency key
            stored_result = idempotency_store.get(idempotency_key)

            if stored_result:
                if stored_result["payload_hash"] != payload_hash:
                    self.send_error_response(
                        409, "Idempotency key already used with a different payload"
                    )
                    return

                self.send_json_response(
                    stored_result["status"], stored_result["response"]
                )
                return

            # 9. Create order
            order_id = len(orders) + 1

            order = {
                "id": order_id,
                "product": normalized_data["product"],
                "quantity": quantity,
            }

            orders[order_id] = order

            # 10. Store original response and fingerprint
            response_data = {"status": "created", "order": order}

            idempotency_store[idempotency_key] = {
                "status": 201,
                "response": response_data,
                "payload_hash": payload_hash,
            }

            # 11. Send response
            self.send_json_response(201, response_data)
            return

        elif self.path == "/login":
            data = self.extract_data()

            if data is None:
                return

            user_name = data.get("username")
            password = data.get("password")
            user = users.get(user_name)

            if (
                not isinstance(user_name, str)
                or not user
                or password != user["password"]
            ):
                self.send_error_response(401, "Invalid username or password")
                return

            # Generate the session ID
            session_id = secrets.token_urlsafe(32)

            # Store the session ID on server
            sessions[session_id] = {"username": user_name}

            self.send_json_response(
                200,
                {"message": "Sucess", "user": user_name},
                {
                    "Cache-Control": "no-store",
                    "Set-Cookie": f"session_id={session_id}; HttpOnly; SameSite=Lax; Path=/",
                },
            )
            return

        elif self.path == "/logout":
            session_id = self.get_session_cookie().value

            # Delete serverside session
            sessions.pop(session_id, None)

            # Expire browser cookie
            self.send_json_response(
                200,
                {"message": "Logout successful"},
                {
                    "Set-Cookie": (
                        "session_id=; Max-Age=0; " "HttpOnly; SameSite=Lax; Path=/"
                    ),
                    "Cache-Control": "no-store",
                },
            )
            return

        else:
            self.send_error_response(404, "Route not found")
            return


server = HTTPServer(("127.0.0.1", 8000), ShopSphereHandler)

print("ShopSphere server running on port 8000")
server.serve_forever()
