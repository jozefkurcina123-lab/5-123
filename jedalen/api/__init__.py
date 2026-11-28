"""HTTP vrstva (FastAPI): iba preklad požiadaviek na služby a doménových chýb na HTTP kódy."""
from .app import create_app

__all__ = ["create_app"]
