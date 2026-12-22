from router import Router
from models import Response


def get_products(request):

    page = request.query.get("page", ["1"])[0]

    return Response(200, f"All products - Page {page}")


def get_product(request):

    product_id = request.params["id"]

    include = request.query.get("include", [""])[0]

    return Response(200, f"Product ID: {product_id}, Include: {include}")


def create_product(request):
    return f"Product created {request}"


router = Router()

router.register("GET", "/api/v1/products", get_products)
router.register("GET", "/api/v1/product/:id", get_product)
router.register("POST", "/api/v1/products", create_product)


print(router.dispatch("GET", "/api/v1/products"))
print(router.dispatch("GET", "/api/v1/product/101"))
print(router.dispatch("POST", "/api/v1/products"))
