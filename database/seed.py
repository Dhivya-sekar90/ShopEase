"""Sample catalogue inserted into an empty database. Prices are in rupees."""

CATEGORIES = ["Electronics", "Fashion", "Home & Kitchen", "Books", "Sports"]

# (category, name, description, price, stock, image)
PRODUCTS = [
    ("Electronics", "Wireless Headphones", "Over-ear Bluetooth headphones with soft cushions and up to 30 hours of playback.", 2499, 25, "headphones.svg"),
    ("Electronics", "Smart Watch", "Fitness tracking, heart-rate monitor and call notifications on a bright display.", 3299, 18, "watch.svg"),
    ("Electronics", "Bluetooth Speaker", "Compact splash-resistant speaker with deep bass for indoor and outdoor use.", 1799, 30, "speaker.svg"),
    ("Fashion", "Cotton T-Shirt", "Breathable 100% cotton crew-neck T-shirt for everyday wear.", 499, 60, "tshirt.svg"),
    ("Fashion", "Everyday Sneakers", "Lightweight sneakers with a cushioned sole for all-day comfort.", 1999, 22, "shoe.svg"),
    ("Fashion", "Laptop Backpack", "Water-resistant backpack with a padded sleeve for laptops up to 15.6 inches.", 1299, 35, "backpack.svg"),
    ("Home & Kitchen", "Ceramic Coffee Mug", "350 ml glazed ceramic mug, microwave and dishwasher safe.", 299, 80, "mug.svg"),
    ("Home & Kitchen", "LED Desk Lamp", "Adjustable desk lamp with three brightness levels.", 899, 28, "lamp.svg"),
    ("Books", "Python Programming Basics", "A beginner-friendly introduction to Python with practical exercises.", 549, 40, "book.svg"),
    ("Books", "Web Development Handbook", "HTML, CSS, JavaScript and Flask fundamentals in one handbook.", 649, 4, "handbook.svg"),
    ("Sports", "Yoga Mat", "6 mm non-slip mat with a carrying strap.", 799, 45, "yogamat.svg"),
    ("Sports", "Training Football", "Size 5 stitched football for practice and casual matches.", 699, 0, "ball.svg"),
]
