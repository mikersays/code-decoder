// A tiny coffee-shop till: tally up the morning's orders.

// One customer's order.
struct Order {
    customer: String,
    price: f64,
}

// Add up the price of every order on the list.
fn total_price(orders: &Vec<Order>) -> f64 {
    let mut total = 0.0;
    for order in orders {
        total += order.price;
    }
    total
}

fn main() {
    let mut orders = Vec::new();

    // The morning's orders so far.
    orders.push(Order { customer: String::from("Ada"), price: 3.5 });
    orders.push(Order { customer: String::from("Grace"), price: 4.25 });
    orders.push(Order { customer: String::from("Linus"), price: 2.75 });

    // Print a little receipt line for each order.
    for order in &orders {
        println!("{} owes {}", order.customer, order.price);
    }

    let total = total_price(&orders);
    if total > 10.0 {
        println!("Busy morning! The till holds {total}");
    } else {
        println!("Quiet so far: only {total} in the till");
    }
}
