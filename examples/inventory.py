# A tiny inventory tracker for a corner shop.

# How many of each item are on the shelves right now.
stock = {"apples": 12, "bananas": 5, "milk": 0}

LOW_STOCK = 6  # Anything below this amount needs reordering.


def restock_message(item, amount):
    """Build a friendly one-line report about a single item."""
    if amount == 0:
        return f"{item}: SOLD OUT - order more today!"
    elif amount < LOW_STOCK:
        return f"{item}: running low, only {amount} left."
    else:
        return f"{item}: fully stocked with {amount} on hand."


# Print a report line for every item in the shop.
print("Daily stock report")
for name, count in stock.items():
    print(restock_message(name, count))

# Gather the names of items that need attention.
low_items = [name for name, count in stock.items() if count < LOW_STOCK]

if low_items:
    print(f"Items to reorder: {len(low_items)}")
else:
    print("Everything is fully stocked. Nice!")
