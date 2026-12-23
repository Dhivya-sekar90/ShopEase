"""Blueprint registration. Each feature area lives in its own module."""
from routes.admin import bp as admin_bp
from routes.auth import bp as auth_bp
from routes.cart import bp as cart_bp
from routes.compare import bp as compare_bp
from routes.orders import bp as orders_bp
from routes.reviews import bp as reviews_bp
from routes.questions import bp as questions_bp
from routes.notifications import bp as notifications_bp
from routes.shop import bp as shop_bp
from routes.wishlist import bp as wishlist_bp


def register_blueprints(app):
    for blueprint in (shop_bp, auth_bp, cart_bp, wishlist_bp, compare_bp, orders_bp, reviews_bp, questions_bp, notifications_bp, admin_bp):
        app.register_blueprint(blueprint)
