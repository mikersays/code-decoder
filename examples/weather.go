// weather.go — a tiny seven-day temperature report.
package main

import "fmt"

// describe turns a temperature into a human-friendly word.
func describe(temp int) string {
	if temp >= 30 {
		return "hot"
	}
	if temp >= 15 {
		return "mild"
	}
	return "cold"
}

func main() {
	// One reading for each day of the week, in degrees Celsius.
	temps := []int{21, 24, 33, 18, 12, 27, 30}
	total := 0

	for i, temp := range temps {
		// Days are numbered starting from 1 for the report.
		fmt.Printf("Day %d: %d degrees (%s)\n", i+1, temp, describe(temp))
		total += temp
	}

	average := total / len(temps)
	fmt.Println("Average for the week:", average)
}
