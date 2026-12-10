from .repository import fetch_user_invoices


class Router:
    def post(self, path: str):
        def decorator(fn):
            return fn
        return decorator


router = Router()


@router.post("/api/v1/checkout")
def create_checkout(session, user_id: int):
    """Create a checkout session for the authenticated user."""
    return fetch_user_invoices(session, user_id)
