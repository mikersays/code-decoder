# playlist.rb — announce the songs on a mix tape and add up its length.

# Turn one song's details into a friendly announcement.
def announcement(title, artist)
  "Now playing: #{title} by #{artist}"
end

# Each song title is matched with how many minutes it lasts.
lengths = { "Yesterday" => 2, "Respect" => 2, "Hey Ya!" => 4 }

# The performers, matched to the same song titles.
artists = {
  "Yesterday" => "The Beatles",
  "Respect" => "Aretha Franklin",
  "Hey Ya!" => "OutKast"
}

total = 0

puts "Your mix tape:"

# Go through every song on the tape, announce it, and keep a running total.
lengths.each do |title, minutes|
  puts announcement(title, artists[title])
  total += minutes
end

# Warn the listener if the tape runs long; otherwise report the total.
if total > 60
  puts "That is over an hour of music!"
else
  puts "Total length: #{total} minutes."
end
