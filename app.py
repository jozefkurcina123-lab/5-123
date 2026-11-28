"""DoTácka - AI asistent pre jedálne TUKE, ktorý skladá jedlo tak, aby si naplno využil dotáciu.

Spustenie:  uv run app.py      (potom http://localhost:8000)
"""
import logging

import uvicorn

from jedalen.api import create_app
from jedalen.config import load_settings
from jedalen.container import build_container

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    uvicorn.run(create_app(build_container(settings)), host="0.0.0.0", port=settings.port)
