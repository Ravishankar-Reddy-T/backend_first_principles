from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import hashlib
import secrets
from http.cookies import SimpleCookie

idempotency_store = {}
orders = {}

users = {"ravi": {"password": "shop123", "username": "ravi"}}
sessions = {}


class ShopSphereHandler(BaseHTTPRequestHandler):

    def send_json_response(self, status_code, data, custom_headers=None):
        body = json.dumps(data).encode("utf-8")

        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))

        # Add optional custom headers
        if custom_headers:
            for name, value in custom_headers.items():
                self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)

    def send_error_response(self, status_code, message):
        self.send_json_response(status_code, {"error": message})

    def get_data(self):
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

    def do_GET(self):
        if self.path == "/health":
            self.send_json_response(200, {"status": "ok", "service": "ShopSphere"})
            return

        self.send_error_response(404, "Route not found")

    def do_POST(self):
        if self.path == "/orders":
            # 1. Validate idempotency key
            idempotency_key = self.headers.get("Idempotency-Key", "").strip()

            if not idempotency_key:
                self.send_error_response(400, "Idempotency-Key required")
                return
            data = self.get_data()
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

        elif self.path == "/login":
            data = self.get_data()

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

            session_id = secrets.token_urlsafe(32)
            sessions[session_id] = {"username": user_name}
            self.send_json_response(
                200,
                {"message": "Sucess", "user": user_name},
                {
                    "Cache-Control": "no-store",
                    "Set-Cookie": f"session_id={session_id}; HttpOnly; SameSite=Lax; Path=/",
                },
            )

        else:
            self.send_error_response(404, "Route not found")
            return


server = HTTPServer(("127.0.0.1", 8000), ShopSphereHandler)

print("ShopSphere server running on port 8000")
server.serve_forever()
