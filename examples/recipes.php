<?php
// recipes.php — a little recipe box that lists dinners and their cooking times.

// Each recipe name is paired with how many minutes it takes to cook.
$recipes = [
    "Tomato Soup" => 25,
    "Veggie Curry" => 40,
    "Pancakes" => 15,
];

// Turn one recipe's details into a friendly line of text.
function describe($name, $minutes) {
    return "$name takes $minutes minutes to cook.";
}

$total = 0;

echo "Tonight's recipe box:\n";

// Announce every recipe and keep a running total of the time.
foreach ($recipes as $name => $minutes) {
    echo describe($name, $minutes) . "\n";
    $total = $total + $minutes;
}

// A little warning if cooking everything would take too long.
if ($total > 60) {
    echo "Cooking everything would take over an hour!\n";
} else {
    echo "You could cook it all in $total minutes.\n";
}
?>
