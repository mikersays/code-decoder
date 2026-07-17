/* bank.c — a tiny savings account simulator */
#include <stdio.h>

#define YEARS 5

/* Work out next year's balance after adding interest. */
double add_interest(double balance, double rate) {
    return balance * (1.0 + rate / 100.0);
}

int main(void) {
    double balance = 1000.0;  /* starting money, in dollars */
    double rate = 3.5;        /* yearly interest, in percent */
    int year;

    printf("Starting balance: %.2f\n", balance);

    /* Grow the balance one year at a time. */
    for (year = 1; year <= YEARS; year++) {
        balance = add_interest(balance, rate);
        printf("After year %d: %.2f\n", year, balance);
    }

    if (balance > 1150.0) {
        printf("Nice! Your savings grew well.\n");
    } else {
        printf("Slow and steady progress.\n");
    }

    return 0;
}
