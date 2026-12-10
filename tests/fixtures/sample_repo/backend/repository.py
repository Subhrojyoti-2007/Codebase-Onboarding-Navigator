from .models import User, Invoice


def fetch_user_invoices(session, user_id: int):
    """Query user and invoice records from database."""
    user = session.query(User)
    return session.query(Invoice)
