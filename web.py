import os
from pathlib import Path
from werkzeug.serving import make_server
from app import create_app

if __name__ == "__main__":
    app = create_app()
    context = None if os.getenv("LOCAL_HTTP") == "1" else "adhoc"
    server = make_server("127.0.0.1", 5052, app, threaded=True, ssl_context=context)
    server.timeout = 1
    try:
        while not Path(".run/stop").exists():
            server.handle_request()
    finally:
        server.server_close()
