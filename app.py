
"""ShopEase - E-Commerce Management System (application entry point)."""
import os

from flask import Flask, g, render_template
from werkzeug.routing import IntegerConverter

from config import Config
from database.db import init_app as init_db_app
from database.db import init_db
from database.db import query
from routes import register_blueprints
from utils.helpers import register_template_helpers
from utils.security import register_security


class DatabaseIdConverter(IntegerConverter):
    """IDs larger than SQLite can store give a 404 instead of crashing with a 500."""

    def __init__(self, url_map, *args, **kwargs):
        kwargs.setdefault("max", 2**63 - 1)

        super().__init__(*args, **kwargs)

        super().__init__(url_map, *args, **kwargs)



def create_app(overrides=None):

    app.url_map.converters["int"] = DatabaseIdConverter
    app.url_map.converters["int"] = DatabaseIdConverter  # before routes are registered

    app.config.from_object(Config)

    if overrides:
        app.config.update(overrides)

    init_db_app(app)
    register_security(app)
    register_template_helpers(app)
    register_blueprints(app)

    @app.context_processor
    def inject_notification_count():
        count = 0


        if g.user and g.user["role"] == "customer":
            row = query(
                "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ? AND is_read = 0",
                (g.user["id"],),
                one=True,
            )
            count = row["tota
        if g.user and g.user["role"] == "customer":
            row = query(
                "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ? AND is_read = 0",
                (g.user["id"],), one=True,
            )
            count = row["total"]

        return {"notification_unread_count": count}

    def error_page(error):
        return render_template("error.html", error=error), error.code

    for code in (400, 403, 404, 405, 413, 500):
        app.register_error_handler(code, error_page)

    # Creates the tables, default admin and sample products on first run.
    with app.app_context():
        init_db()

    return app


# Vercel requires a top-level Flask application instance.
app = create_app()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
