// A tiny shopping cart: add items up, apply a discount, and print a receipt.

const cart = [
  { name: "apples", price: 3.5 },
  { name: "bread", price: 2.25 },
  { name: "cheese", price: 6.0 },
];

// Work out the price of everything in the cart combined.
function calculateTotal(items) {
  let total = 0;
  for (const item of items) {
    total += item.price;
  }
  return total;
}

let total = calculateTotal(cart);

// Big orders get 10% off.
if (total > 10) {
  total = total * 0.9;
  console.log("Discount applied!");
}

// Print one line per item, then the final amount owed.
cart.forEach(item => console.log(`- ${item.name}`));
console.log(`You owe $${total.toFixed(2)}`);
