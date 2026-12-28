"""Writes samples/coffee_sales_2026.csv: a deliberately messy export from a made-up coffee chain.

Planted findings: the Airport store collapses from August, delivery grows but earns poor ratings,
and iced drinks take over in summer. Planted mess: currency text, blanks, duplicates, emails, phones.
"""
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
STORES = {"Downtown": 1.25, "Airport": 1.2, "Riverside": 0.9, "University": 1.0, "Old Town": 0.75}
MENU = [("Flat white", "Coffee", 4.5), ("Cappuccino", "Coffee", 4.2), ("Espresso", "Coffee", 2.9), ("Iced latte", "Iced drinks", 5.2),
        ("Cold brew", "Iced drinks", 4.9), ("Croissant", "Bakery", 3.4), ("Banana bread", "Bakery", 3.9), ("Beans 1kg", "Retail", 24.0)]
NAMES = ["ava", "liam", "noor", "emma", "omar", "zoe", "ravi", "mia", "kai", "lena"]
rows = []
for day in pd.date_range("2026-01-01", "2026-12-20"):
    summer = day.month in (6, 7, 8)
    share = 0.10 + 0.26 * (day.day_of_year / 354)
    for store, size in STORES.items():
        closed_gate = store == "Airport" and day.month >= 8
        n = rng.poisson(2.1 * size * (0.42 if closed_gate else 1) * (1.25 if day.day_of_week >= 5 else 1))
        for _ in range(n):
            w = np.array([3, 3, 2, 3.6 if summer else 0.9, 3 if summer else 0.8, 2, 1.5, 0.5])
            item, cat, price = MENU[rng.choice(len(MENU), p=w / w.sum())]
            channel = "Delivery" if rng.random() < share else rng.choice(["In store", "App"], p=[0.7, 0.3])
            qty = int(rng.choice([1, 2, 3, 4], p=[0.5, 0.3, 0.13, 0.07]))
            rating = np.clip(rng.normal(3.3 if channel == "Delivery" else 4.4, 0.6), 1, 5)
            who = f"{rng.choice(NAMES)}{rng.integers(1, 400)}"
            rows.append((day.strftime("%Y-%m-%d"), store, channel, item, cat, qty, f"${price:.2f}", f"${price * qty:.2f}",
                         "" if rng.random() < 0.12 else f"{rating:.1f}", f"{who}@example.com", f"+1 555 01{rng.integers(0, 100):02d} {rng.integers(1000, 9999)}"))
df = pd.DataFrame(rows, columns=["Order Date", "Store", "Channel", "Item", "Category", "Qty", "Unit Price", "Total Sales ($)",
                                 "Rating", "Customer Email", "Phone"])
df.insert(0, "Order ID", np.arange(10001, 10001 + len(df)))
df = pd.concat([df, df.sample(15, random_state=1)]).sort_values("Order ID")
df.to_csv(Path(__file__).parent / "coffee_sales_2026.csv", index=False, lineterminator="\n")
